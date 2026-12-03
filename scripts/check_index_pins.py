#!/usr/bin/env python3

# Copyright 2026 FlagOS Contributors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Check that every published vllm wheel can resolve its own repacked pins.

A repacked vllm wheel pins the repacked siblings it was built against to an
exact local version (`xgrammar==0.2.8+flagos`, ...). Under PEP 440 only an
index carrying that exact version satisfies the pin, so the whole set has to
sit on every index that serves the wheel — and the compiled members have to
carry a tag the index's interpreter can install.

That is not self-evident from the config: a vendor whose backends run one
python version receives one set, and a vendor that later adds a second
interpreter needs the matching set too. Two such gaps shipped before this
existed (mthreads' cp312 xgrammar, kunlunxin's after it moved to 3.12), and
both only surfaced when someone tried to install.

What is checked is the (python, vllm version) pairs `configs.yaml` declares,
not the versions on the index: a retired version's wheels stay served, so its
set is history rather than a gap.

Usage:
  python3 scripts/check_index_pins.py                    # every vendor index
  python3 scripts/check_index_pins.py --repos flagos-pypi-kunlunxin
  python3 scripts/check_index_pins.py --versions 0.32.0

Exit status 1 on any pin the index cannot satisfy.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
NEXUS = "https://resource.flagos.net"

# Vendors whose wheels are built for aarch64; everything else is x86_64. The
# machine type lives in the base image, not configs.yaml, so it is stated here
# and only used to reject a sibling built for the wrong architecture.
AARCH64_VENDORS = {"ascend"}


def api(url: str):
    with urllib.request.urlopen(url, timeout=90) as response:
        return json.load(response)


def simple_links(repo: str, name: str) -> list[tuple[str, str]]:
    """(filename, url) for one package, as pip reads the index.

    The PEP 503 page, not the REST asset search: the search API also lists
    assets whose blob is gone (they 404 on download and are absent from the
    simple page), so reading it would report a wheel pip never offers.
    """
    base = f"{NEXUS}/repository/{repo}/simple/{urllib.parse.quote(name)}/"
    try:
        with urllib.request.urlopen(base, timeout=90) as response:
            page = response.read().decode(errors="replace")
    except urllib.error.HTTPError:
        return []                   # the index serves nothing under this name
    links = []
    for href, text in re.findall(r'<a href="([^"#]+)[^"]*"[^>]*>([^<]+)</a>', page):
        if href.endswith(".whl"):
            links.append((text.strip(), urllib.parse.urljoin(base, href)))
    return links


def vendor_of(repo: str) -> str:
    prefix = "flagos-pypi-"
    return repo[len(prefix):] if repo.startswith(prefix) else repo


def fetch(url: str, dst: Path) -> bool:
    """curl, with the retries and hard timeout these mirrors need."""
    for _ in range(3):
        subprocess.run(["curl", "-sS", "-L", "--max-time", "180", "--retry", "2",
                        "-o", str(dst), url], capture_output=True)
        if dst.exists() and dst.stat().st_size > 10000:
            return True
    return False


def flagos_pins(wheel: Path) -> dict[str, str]:
    """{name: version} for every `==<version>+flagos` pin in the wheel."""
    import zipfile

    with zipfile.ZipFile(wheel) as archive:
        metadata = [n for n in archive.namelist() if n.endswith("METADATA")][0]
        text = archive.read(metadata).decode(errors="replace")
    pins = {}
    for line in text.splitlines():
        if not line.startswith("Requires-Dist"):
            continue
        body = line.split(":", 1)[1].strip()
        match = re.match(r"([A-Za-z0-9_.-]+)(\[[^\]]*\])?==([^;\s]+)\+flagos", body)
        if match:
            pins[re.sub(r"[-_.]+", "-", match.group(1)).lower()] = match.group(3)
    return pins


def wheel_tag(filename: str) -> tuple[set[str], bool, str | None]:
    """(python tags, stable ABI, machine) the filename declares.

    `py3` wheels run on any interpreter and `abi3` ones on any interpreter at
    or above the one they name; a plain `cp3xx` runs on that interpreter only.
    A `py3-none-any` wheel names no machine.
    """
    name = filename[:-4] if filename.endswith(".whl") else filename
    parts = name.rsplit("-", 3)
    if len(parts) < 4:
        return set(), False, None
    _, pythons, abis, platform = parts
    tags = {p for p in pythons.split(".") if p.startswith("cp")}
    machine = None
    for candidate in ("aarch64", "x86_64"):
        if platform.endswith(candidate):
            machine = candidate
    return tags, "abi3" in abis.split("."), machine


def installable(filename: str, python: str, machine: str) -> bool:
    """Whether an interpreter `python` on `machine` can install this wheel."""
    tags, stable_abi, wheel_machine = wheel_tag(filename)
    if wheel_machine is not None and wheel_machine != machine:
        return False
    if not tags or stable_abi:   # py3-* / cp3X-abi3
        return True
    return "cp" + python.replace(".", "") in tags


def declared_targets() -> dict[str, set[tuple[str, str]]]:
    """vendor -> {(python, vllm version)} the backends actually declare.

    Read as pairs, not as two independent sets: a vendor may run 3.10 and 3.12
    while only the 3.10 backend declares vllm 0.24.0 (mthreads), and crossing
    the sets would demand a cp312 build that nothing installs. A version no
    backend declares any more is retired — its wheels stay served, but a missing
    sibling under it is history, not a gap.
    """
    config = yaml.safe_load((ROOT / "configs.yaml").read_text(encoding="utf-8"))
    targets: dict[str, set[tuple[str, str]]] = {}
    for vendor, backends in config["vendors"].items():
        for spec in backends.values():
            python = spec.get("python")
            for app in spec.get("deps_app") or {}:
                match = re.match(r"vllm([0-9].*)$", app)
                if match and python:
                    targets.setdefault(vendor, set()).add((python, match.group(1)))
    return targets


def check(repo: str, targets: set[tuple[str, str]], versions: set[str],
          work: Path) -> list[tuple[str, str, str]]:
    vendor = vendor_of(repo)
    machine = "aarch64" if vendor in AARCH64_VENDORS else "x86_64"
    problems = []
    siblings: dict[str, list[str]] = {}
    seen: dict[str, dict[str, str]] = {}

    for filename, url in simple_links(repo, "vllm"):
        match = re.match(r"vllm-([0-9][^-]*)", filename)
        base = match.group(1).split("+")[0] if match else ""
        if versions and base not in versions:
            continue
        # Interpreters a backend of this vendor runs this version on. Empty
        # means nothing here installs the version — retired, or never admitted.
        pythons = {python for python, version in targets if version == base}
        if not pythons:
            continue

        if filename not in seen:
            target = work / filename
            if not fetch(url, target):
                problems.append((repo, filename, "the wheel could not be read"))
                continue
            try:
                seen[filename] = flagos_pins(target)
            except Exception as error:      # a corrupt download is a finding too
                problems.append((repo, filename, f"metadata unreadable ({error})"))
                seen[filename] = {}
            finally:
                if target.exists():
                    target.unlink()

        for package, version in sorted(seen[filename].items()):
            if package not in siblings:
                siblings[package] = [n for n, _ in simple_links(repo, package)]
            available = [n for n in siblings[package] if f"-{version}+flagos-" in n]
            if not available:
                problems.append((repo, filename,
                                 f"{package}=={version}+flagos is not on the index"))
                continue
            # One build per interpreter: a compiled sibling built for 3.10 does
            # nothing for the backend that moved to 3.12, and the index looks
            # complete either way.
            for python in sorted(pythons):
                if not any(installable(n, python, machine) for n in available):
                    problems.append((repo, filename,
                                     f"{package}=={version}+flagos has no build for "
                                     f"python {python} on {machine}"))
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repos", nargs="*",
                        help="indexes to check (default: every flagos-pypi-* hosted repo)")
    parser.add_argument("--versions", nargs="*",
                        help="vllm versions to check (default: the ones configs.yaml "
                             "still declares)")
    args = parser.parse_args()

    known = declared_targets()
    if args.repos:
        repos = args.repos
    else:
        repos = sorted(r["name"] for r in api(f"{NEXUS}/service/rest/v1/repositories")
                       if r.get("format") == "pypi"
                       and r["name"].startswith("flagos-pypi-"))

    # An explicit --versions (the publish step passes the one it just uploaded)
    # narrows the walk; the (python, version) pairs always come from configs.
    versions = set(args.versions or [])
    work = Path(tempfile.mkdtemp(prefix="index-pins-"))
    problems = []
    checked = 0
    for repo in repos:
        vendor = vendor_of(repo)
        if vendor not in known:
            continue            # hosted/daily carry no vendor backend to check against
        checked += 1
        problems.extend(check(repo, known[vendor], versions, work))

    for repo, filename, detail in problems:
        print(f"  {repo:24s} {filename:52s} {detail}")
    if problems:
        print(f"\n{len(problems)} unsatisfiable pin(s): publish the missing set to that "
              f"index (vllm-wheel.yml with pypi_repo=<index>).", file=sys.stderr)
        return 1
    print(f"every repacked pin resolves on the {checked} index(es) checked")
    return 0


if __name__ == "__main__":
    sys.exit(main())
