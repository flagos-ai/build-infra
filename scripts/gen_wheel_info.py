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

"""Record wheel publish events into ``packaging/packages.yaml``.

``packaging/packages.yaml`` is the wheel package catalog: each version row's
``python`` / ``os`` / ``arch`` describe the wheel those events published, and
``pypi_index`` names the one lane the site links to. Where a build publishes and
which lane we advertise are separate facts — a release may fan out to every
vendor index for convenience and still be advertised on one. The human copy —
package order, ``short_name``, and the per-version ``desc_zh`` / ``desc_en`` /
``notes`` / ``notes_en`` — is hand-written, edited in place.

So the publish step of every wheel workflow (the single source of truth for what
exists) appends one line to a manifest, and ``record`` merges those lines into
the catalog: only the four machine fields of the matching ``(name, version)``
row are touched, so the hand-written descriptions around them survive. A version
published twice from the same lane merges into the row already there rather than
duplicating it, which is what makes a re-run of a publish a no-op — no commit,
no PR. A version nobody has described yet gets a stub row and a printed note,
so the record PR shows a reviewer what still needs writing.

Events only, never full revalidation: a row keeps the platform of the events that
produced it, and an event that was later superseded is kept.

The catalog's other top-level key, ``sources``, records where each package's
source download lives: a ``url`` template, the source's own ``versions`` (which
are independent of the wheel versions — a batch of platform wheels can share one
source, and a source version can be a fork branch number unrelated to the wheel
version), plus the package-level descriptions the site renders. A repository is
a one-time fact no publish step can observe, so ``record`` never writes that
half — not even for a package publishing for the first time.

The file is written back through the YAML dumper, so its layout (key order, list
indentation) is the dumper's and a comment written inside it does not survive a
record. Hand-written field *values* do.

Usage::

    python3 scripts/gen_wheel_info.py record --manifest .wheel-info/manifest.tsv \\
        --workflow flagcx [--dry-run]
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from git_ops import (  # noqa: E402
    REPO_ROOT,
    _git,
    _run_suffix,
    open_pr,
    push_record_branch,
)

CATALOG = REPO_ROOT / "packaging" / "packages.yaml"

# A compiled wheel's filename carries the interpreter tag and the platform
# tag; a pure-Python wheel is py3-none-any. ``version`` here is the wheel's
# own version string — the catalog version may differ (e.g. megatron-core
# wheel filenames carry a +fl.<date>.g<sha> local segment while the catalog
# rows are +<mlf-branch>), so a manifest line only takes the version from the
# filename when it left its own column empty.
_WHEEL_RE = re.compile(
    r"^(?P<pkg>[^-]+)-(?P<version>[^-]+)-(?P<py>[^-]+)-(?P<abi>[^-]+)-(?P<plat>[^/]+)\.whl$"
)

# Platform tag → (os, arch). Compiled wheels are linux; any is the pure wheel.
_OS_ARCH = {
    "linux_x86_64": ("linux", "linux_x86_64"),
    "linux_aarch64": ("linux", "linux_aarch64"),
    "any": ("any", "any"),
}

# The lane a wheel is advertised on. Publishing and advertising are two
# different facts: a release may fan out to every vendor index for convenience,
# while the site links to exactly one download. Daily wheels are not catalogued
# at all, so `flagos-pypi-daily` never designates a row.
_ADVERTISED_LANE = "flagos-pypi-hosted"

# Lanes that never designate a catalog row: the dev lane, and a release cycle's
# candidate lane, whose wheels are being tested, not released. Vendor lanes are
# words, a digit-only name cannot be one.
_NON_CATALOG_LANES = ("flagos-pypi-daily",)
_CANDIDATE_LANE_RE = re.compile(r"flagos-pypi-\d+$")

# Repacked upstream products: rebuilt for internal use, distributed only on the
# vendor indexes, never a download the site offers.
_REPACKED_PACKAGES = ("vllm", "sglang")

# setuptools-scm's branch-head encodings: a commit local (`+g<sha7>`, sometimes
# with `.d<date>`) and the `.devN` marker.
_BRANCH_HEAD_RE = re.compile(r"\.dev\d|(?:^|\+)g[0-9a-f]{7}(?:\.|$)|\.d\d{8}")

# PEP 440 pre-release markers on one version segment: `aN` / `bN` / `rcN`, in
# the public segment or in a local label (TE-FL carries its fork version there:
# 2.17.0+fl.0.4.0rc1).
_PRERELEASE_RE = re.compile(r"^\d*(?:a|b|rc)\d+$")

# A version row's key order. A row created here has to match what a hand-written
# one looks like, or the merge would silently reformat the file around it.
_ROW_KEYS = ("version", "pypi_index", "desc_zh", "desc_en", "notes", "notes_en",
             "python", "os", "arch")
# Machine fields the record may write. All four are scalars because a row is one
# wheel: several python/os/arch values would describe a product that does not
# exist, and several indexes would describe lanes nobody links to.
_MACHINE_FIELDS = ("pypi_index", "python", "os", "arch")


# ── manifest → catalog merge ────────────────────────────────────────────────


def _parse_wheel(filename: str) -> tuple[str, str, str, str] | None:
    """Return (version, python_tag, os, arch) from a wheel filename, or None."""
    m = _WHEEL_RE.match(filename)
    if not m:
        return None
    plat = m.group("plat")
    if plat not in _OS_ARCH:
        return None
    os_, arch = _OS_ARCH[plat]
    return m.group("version"), m.group("py"), os_, arch


def _manifest_rows(manifest: Path) -> list[tuple[str, str, str, str]]:
    """[(pkg, version, index, filename)] from the manifest.

    ``pkg`` is the catalog package name, which the filename cannot be trusted to
    spell (vllm_plugin_fl builds ``vllm-plugin-fl``), so the hook states it.
    """
    rows = []
    for line in manifest.read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 4:
            sys.exit(f"Error: manifest line must have 4 tab-separated fields: {line!r}")
        pkg, version, index, filename = parts
        if not version:
            parsed = _parse_wheel(filename)
            if not parsed:
                sys.exit(f"Error: cannot derive version from wheel filename: {filename}")
            version = parsed[0]
        rows.append((pkg, version, index, filename))
    return rows


def _advertised_index(lanes, current: str) -> str:
    """The one lane the site links to, out of every lane a wheel sits on.

    No hosted copy and several vendor copies means the link is a decision, not
    a derivation: the row keeps what it already had and the reviewer sets it.
    """
    lanes = {i for i in lanes if i}
    if _ADVERTISED_LANE in lanes:
        return _ADVERTISED_LANE
    if len(lanes) == 1:
        return next(iter(lanes))
    return current or ""


def _as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [v for v in value if v]
    return [value] if value else []


def _merge_event(row: dict, index: str, py: str, os_: str, arch: str) -> bool:
    """Merge one publish event into a row; True if changed.

    The row is one wheel (version + python + os + arch) and carries the single
    lane it is advertised on. An event from any other lane leaves the row
    alone — the bytes being copied to a vendor index does not move the download
    link. Unchanged means the event was already recorded, which is the whole
    idempotency story.
    """
    current = row.get("pypi_index")
    if isinstance(current, list):
        # A legacy multi-lane row: which one we advertise is a human decision,
        # so the event neither grows nor shrinks it.
        advertised = current
    else:
        advertised = _advertised_index([current, index], current or "")
    new = {
        "pypi_index": advertised,
        "python": py,
        "os": os_,
        "arch": arch,
    }
    changed = False
    for field, value in new.items():
        if row.get(field) != value:
            row[field] = value
            changed = True
    return changed


def _find_package(data: dict, pkg: str) -> dict | None:
    for p in data.get("wheels", []):
        if p.get("name") == pkg:
            return p
    return None


def _find_wheel(pkg_block: dict, version: str, py: str, os_: str, arch: str) -> dict | None:
    """The row for one specific wheel: same version AND same platform triple.

    A version can carry several rows (cp310/linux_x86_64, cp310/linux_aarch64,
    …), so the platform is part of the row's identity, not a value inside it.
    """
    for v in pkg_block.get("versions", []):
        if (v.get("version") == version and v.get("python") == py
                and v.get("os") == os_ and v.get("arch") == arch):
            return v
    return None


def _new_row(version: str, py: str, os_: str, arch: str) -> dict:
    row = {k: None for k in _ROW_KEYS}
    row["version"] = version
    for k in ("desc_zh", "desc_en", "notes", "notes_en"):
        row[k] = ""
    for k in ("python", "os", "arch"):
        row[k] = ""
    row["pypi_index"] = ""
    row["python"] = py
    row["os"] = os_
    row["arch"] = arch
    return row


def _is_prerelease(version: str) -> bool:
    """True when any version segment carries an ``aN`` / ``bN`` / ``rcN`` marker."""
    return any(_PRERELEASE_RE.match(part) for part in re.split(r"[.+-]", version))


def _skip_reason(pkg: str, version: str, index: str) -> str | None:
    """Why a publish event must not create or touch a catalog row, if it must not.

    A repacked wheel is an upstream product rebuilt for internal use and is
    distributed only on the vendor indexes, so it is never a download the site
    offers. Daily builds, release-cycle candidate lanes, and wheels cut from a
    branch head have no release identity; the latter's version carries the
    commit or a ``.dev`` marker. A pre-release (``aN`` / ``bN`` / ``rcN``) is
    published for testing only, so the catalog records just the formal release.
    """
    if pkg in _REPACKED_PACKAGES:
        return "repacked wheels are internal, not catalogued"
    if index in _NON_CATALOG_LANES or _CANDIDATE_LANE_RE.match(index):
        return f"`{index}` is a scratch lane, not a release"
    if _BRANCH_HEAD_RE.search(version):
        return "branch-head builds are not catalogued"
    if _is_prerelease(version):
        return "pre-release wheels are not catalogued"
    return None


def _apply_manifest(data: dict, manifest: Path) -> tuple[int, list[str]]:
    """Merge every manifest line into the catalog; return (changed rows, notes)."""
    changed = 0
    notes = []
    for pkg, version, index, filename in _manifest_rows(manifest):
        parsed = _parse_wheel(filename)
        if not parsed:
            sys.exit(f"Error: cannot parse wheel filename: {filename}")
        _version, py, os_, arch = parsed

        skip = _skip_reason(pkg, version, index)
        if skip:
            notes.append(f"skipped `{pkg} {version}`: {skip}")
            continue

        pkg_block = _find_package(data, pkg)
        if pkg_block is None:
            # A package nobody has described yet. Its short_name and descriptions
            # are stubs so the row is visible in the record PR, where the review
            # catches them before merge — render never invents human copy.
            pkg_block = {"name": pkg, "short_name": pkg, "versions": []}
            data.setdefault("wheels", []).append(pkg_block)
            notes.append(f"new package `{pkg}`: fill in short_name, desc_zh, desc_en")
        row = _find_wheel(pkg_block, version, py, os_, arch)
        if row is None:
            row = _new_row(version, py, os_, arch)
            pkg_block.setdefault("versions", []).append(row)
            notes.append(
                f"new wheel `{pkg} {version} {py}/{arch}`: fill in desc_zh, desc_en")
        if _merge_event(row, index, py, os_, arch):
            changed += 1
    return changed, notes


def _dump(data: dict) -> str:
    return yaml.safe_dump(
        data, sort_keys=False, allow_unicode=True, default_flow_style=False
    )


# ── subcommands ─────────────────────────────────────────────────────────────


def cmd_record(args: argparse.Namespace) -> None:
    """Merge the manifest into the catalog → commit as flagos-ci → PR."""
    manifest = Path(args.manifest)
    if not manifest.is_file():
        sys.exit(f"Error: manifest not found: {manifest}")
    if not CATALOG.is_file():
        sys.exit(f"Error: {CATALOG} not found — nothing to merge into")

    data = yaml.safe_load(CATALOG.read_text()) or {}
    changed, notes = _apply_manifest(data, manifest)
    for note in notes:
        print(f"note: {note}")
    if not changed:
        print("every manifest line is already in the catalog — nothing to do")
        return
    text = _dump(data)

    if args.dry_run:
        # Nothing has been written yet, so a dry run only has to not write.
        old = CATALOG.read_text().splitlines()
        new = text.splitlines()
        sys.stdout.writelines(
            line + "\n" for line in difflib.unified_diff(
                old, new, "packaging/packages.yaml", "packaging/packages.yaml",
                lineterm="", n=2,
            )
        )
        print(f"[dry-run] {changed} row(s) would change — nothing written, no PR")
        return

    CATALOG.write_text(text)
    print(f"{changed} row(s) updated in {CATALOG}")

    workflow = args.workflow or "wheel"
    # Per-run: concurrent dispatches of the same workflow (one per backend) each
    # rewrite these rows, and one shared branch made every run but the first
    # lose its rebase and drop its record (#2007).
    branch = f"auto/wheel-info-{workflow}{_run_suffix()}"
    commit_msg = f"docs(wheel-info): record {workflow} wheel publish"
    _git("add", "packaging/packages.yaml", check=False)
    if _git("diff", "--cached", "--quiet", check=False).returncode == 0:
        print("no wheel-info changes after recording — nothing to PR")
        return

    push_record_branch(branch, commit_msg)
    open_pr(branch, commit_msg, (
        f"The `{workflow}` wheel workflow published wheels to the vendor PyPI and recorded "
        "the publish events into the matching rows of `packaging/packages.yaml` "
        "(`pypi_index` / `python` / `os` / `arch` only — the hand-written descriptions are "
        "left as they are). No functional changes; the publish step keeps the catalog "
        "current from now on — see scripts/gen_wheel_info.py.\n\n"
        "This PR was written in part with the assistance of generative AI."
    ), base=args.base)


# ── CLI ─────────────────────────────────────────────────────────────────────


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Record wheel publish events into the wheel package catalog",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    subs = parser.add_subparsers(dest="command", required=True)

    rp = subs.add_parser("record", help="Merge the manifest into the catalog, commit, open a PR")
    rp.add_argument("--manifest", required=True, help="path to the manifest TSV")
    rp.add_argument("--workflow", default="", help="workflow name → branch auto/wheel-info-<workflow>")
    rp.add_argument("--base", default="", help="PR base ref (default GITHUB_REF_NAME or main)")
    rp.add_argument("--dry-run", action="store_true", help="print the would-be diff; write nothing")
    rp.set_defaults(func=cmd_record)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
