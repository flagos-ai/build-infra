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

"""Fail a build job before it starts when a filesystem it writes to is full.

The gate used to read `df -P .`, the checkout's filesystem. On the runners whose
Docker data root is a separate volume (`/data/docker`,
`/flagos-cim/dockerRootDir`) that measures a filesystem the build barely
touches: the flagtree RC run of 2026-12-13 passed its own gate with 148 GB free
on `/` and then died in the linker with "No space left on device" on a `/data`
holding 7 GB. Image layers, build cache and the build's scratch all live under
Docker's data root, so it is the daemon that is asked where that is -- never
assumed to be `/var/lib/docker`.

Containerd's root is a hard check only when Docker is not on the classic
`overlay2` graph driver, the one configuration in which layer data lands there
instead of under the data root (see docs/runner-disk-migration.md); it is
reported either way. Filesystems that coincide with the workspace's are checked
once, at the strictest floor that applies to them.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys


def _run(cmd: list[str]) -> str | None:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def _containerd_root() -> str | None:
    """The snapshot root from containerd's effective config, if it can be read."""
    text = _run(["containerd", "config", "dump"])
    if text is None:
        try:
            with open("/etc/containerd/config.toml", encoding="utf-8") as f:
                text = f.read()
        except OSError:
            return None
    m = re.search(r'^\s*root\s*=\s*"([^"]+)"', text, re.M)
    return m.group(1) if m else None


def _free_gb(path: str) -> float:
    st = os.statvfs(path)
    return st.f_bavail * st.f_frsize / 1024**3


def _mount_of(path: str) -> str:
    """The mount point `df` reports for this path."""
    out = _run(["df", "-P", path])
    if out and len(out.splitlines()) > 1:
        return out.splitlines()[-1].split()[-1]
    return os.path.realpath(path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--min-gb", type=int, default=10,
                    help="free space Docker's storage must have (default 10)")
    ap.add_argument("--workspace-min-gb", type=int, default=5,
                    help="free space the checkout's filesystem must have (default 5)")
    ap.add_argument("--path", default=".", help="the workspace (default: cwd)")
    args = ap.parse_args()

    # role -> (path, floor, hard). hard=False is reported and never fails.
    checks: dict[str, tuple[str, int, bool]] = {
        "workspace": (os.path.abspath(args.path), args.workspace_min_gb, True),
    }
    data_root = _run(["docker", "info", "--format", "{{.DockerRootDir}}"])
    driver = _run(["docker", "info", "--format", "{{.Driver}}"])
    if data_root:
        checks["docker root"] = (data_root, args.min_gb, True)
    else:
        print("::notice::docker info unavailable — only the workspace is checked")
    ctr_root = _containerd_root()
    if ctr_root:
        # Classic overlay2 keeps layers under the data root; anything else
        # (containerd image store) puts them here, where the data root's free
        # space says nothing about them.
        checks["containerd root"] = (ctr_root, args.min_gb, driver not in (None, "overlay2"))

    # One check per filesystem: roles sharing a device share its free space, so
    # the strictest floor among them is the one that applies.
    by_device: dict[int, list[str]] = {}
    for role, (path, _, _) in checks.items():
        if os.path.exists(path):
            by_device.setdefault(os.stat(path).st_dev, []).append(role)

    failures: list[tuple[str, str, int, float]] = []
    for roles in by_device.values():
        path = checks[roles[0]][0]
        free = _free_gb(path)
        hard = [checks[r] for r in roles if checks[r][2]]
        floor = max((f for _, f, _ in hard), default=None)
        label = " + ".join(roles)
        want = f"wants {floor}G" if floor is not None else "reported only"
        print(f"{label:<32} {path:<28} on {_mount_of(path):<22} "
              f"{free:6.1f}G free ({want})")
        if floor is not None and free < floor:
            failures.append((label, path, floor, free))

    if not failures:
        return 0
    for label, path, floor, free in failures:
        print(f"ERROR: {label} ({path}) has {free:.1f}G free, this job wants {floor}G",
              file=sys.stderr)
        print(_run(["df", "-h", path]) or "", file=sys.stderr)
    print("ERROR: insufficient disk space — clean the runner's Docker first "
          "(`docker builder prune`, `docker image prune`), it is shared.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
