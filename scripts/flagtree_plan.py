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

"""Build a FlagTree wheel matrix from packaging/flagtree/backends.yaml.

Both wheel lines plan here:

  daily  `<version_base>.dev<date>`, dist `flagtree-<backend>` -> flagos-pypi-daily
  rc     `<version_base>.post<date>+<label>`, dist `flagtree`   -> candidate lane

Usage:
  python3 scripts/flagtree_plan.py --line daily
  python3 scripts/flagtree_plan.py --line rc --rows amd --event workflow_dispatch
  python3 scripts/flagtree_plan.py --line rc --emit repo

stdout carries the matrix or the repo; progress goes to stderr.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from runner_info import DEFAULT_KEY, labels_for  # noqa: E402

NEXUS = os.environ.get("NEXUS_BASE", "https://resource.flagos.net/repository")


def _load(rel: str) -> dict:
    return yaml.safe_load((ROOT / rel).read_text(encoding="utf-8"))


def _wheel_stem(dist: str, version: str) -> str:
    # bdist_wheel's spelling: PEP 503 canonical, then `-` to `_`.
    return f"{re.sub(r'[^A-Za-z0-9]+', '_', dist).lower()}-{version}"


def _runners_for(runners: dict, key: str) -> str:
    labels = labels_for(runners, key) or (["ubuntu-latest"] if key == DEFAULT_KEY else None)
    if not labels:
        raise SystemExit(f"runners_from: '{key}' is not in .github/build-config.yml runners")
    # JSON string: a bare `runs-on: matrix.runson` queues forever.
    return json.dumps(labels)


def _relabel(label: str, ref: str) -> str:
    """Keep the label's backend token, take its triton line from the ref."""
    m = re.search(r"triton(\d+\.\d+)", ref) or re.search(r"(\d+\.\d+)$", label)
    return re.sub(r"\d+(?:\.\d+)*$", "", label) + m.group(1) if m else label


def _published(filename: str, repo: str, dist: str) -> bool:
    url = f"{NEXUS}/{repo}/simple/{re.sub(r'[-_.]+', '-', dist).lower()}/"
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            return filename.encode() in r.read()
    except Exception as e:
        print(f">>> index not readable ({e}) -- building", file=sys.stderr)
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--line", choices=("daily", "rc"), required=True)
    ap.add_argument("--rows", nargs="*", default=[])
    ap.add_argument("--ref", default="")
    ap.add_argument("--builder-image", action="append", default=[],
                    help="backend=ref override, repeatable")
    ap.add_argument("--event", default="workflow_dispatch")
    ap.add_argument("--date", default="", help="UTC date override, for tests")
    ap.add_argument("--emit", choices=("matrix", "repo"), default="matrix")
    args = ap.parse_args()

    build_config = _load(".github/build-config.yml")
    stack = _load("configs.yaml")["version"]
    registry = build_config["registry"]
    runners = build_config["runners"]
    backends = _load("packaging/flagtree/backends.yaml")["backends"]

    if args.line == "rc":
        # The candidate lane follows the stack version: 2.3.0 -> flagos-pypi-230.
        major, minor, _ = stack.split(".")
        repo = f"flagos-pypi-{major}{minor}0"
    else:
        repo = os.environ.get("PYPI_REPO") or "flagos-pypi-daily"
    if args.emit == "repo":
        print(repo)
        return 0

    overrides = {}
    for pair in args.builder_image:
        name, _, ref = pair.partition("=")
        if not ref:
            raise SystemExit(f"--builder-image: '{pair}' is not backend=ref")
        overrides[name] = ref
    unknown = set(overrides) - set(backends)
    if unknown:
        raise SystemExit(f"--builder-image names unknown backend(s): {' '.join(sorted(unknown))}")

    # Naming a row asks for that row, including one the schedule does not build
    # yet; the schedule takes no selection.
    named = args.rows
    unknown = [r for r in named if r not in backends]
    if unknown:
        raise SystemExit(f"unknown backend(s): {' '.join(unknown)}")

    date = args.date or datetime.now(timezone.utc).strftime("%Y%m%d")
    on_schedule = args.event == "schedule"

    rows = []
    for name, cfg in backends.items():
        if named and name not in named:
            continue
        block = cfg.get(args.line) or {}
        if not block:
            continue
        if not (block.get("enabled") or named):
            continue
        # This line builds on a published builder stage; a row whose cold base is
        # its runtime image has no such stage to derive.
        if args.line == "rc" and (cfg.get("builder") or {}).get("base_image") == "runtime":
            raise SystemExit(f"rc: {name} builds on its runtime image")

        ref = args.ref or block.get("ref") or "main"
        wheel_tag = (cfg.get("daily") or {}).get("wheel_tag")
        if not wheel_tag:
            raise SystemExit(f"{args.line}: {name} declares no daily.wheel_tag")

        if args.line == "rc":
            label = block.get("label") or ""
            if args.ref and label:
                label = _relabel(label, ref)
            version = f"{block['version_base']}.post{date}" + (f"+{label}" if label else "")
            dist = "flagtree"
        else:
            version = f"{block['version_base']}.dev{date}"
            dist = block["dist_name"]

        filename = f"{_wheel_stem(dist, version)}-{wheel_tag}.whl"
        if on_schedule and _published(filename, repo, dist):
            print(f">>> {name}: {filename} already published -- skipped", file=sys.stderr)
            continue

        builder = overrides.get(name) or (
            f"{registry['host']}/{registry['prefixes']['builder']}/{cfg['builder_image']}:{stack}")
        print(f">>> {name}: {filename} from {ref} on {builder}", file=sys.stderr)
        rows.append({
            "name": name,
            "containerfile": cfg["containerfile"],
            "builder_image": builder,
            "runson": _runners_for(runners, cfg["runners_from"]),
            "disk_min_gb": cfg["disk_min_gb"],
            "dist_name": dist,
            "version": version,
            "wheel": _wheel_stem(dist, version),
            "wheel_tag": wheel_tag,
            "ref": ref,
        })

    print(json.dumps({"include": rows}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
