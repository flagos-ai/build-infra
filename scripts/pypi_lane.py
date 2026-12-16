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

"""The index URL of a named PyPI repo, on the Nexus a backend's nodes reach.

The vendor index is derived from the backend key (configs.yaml ``pypi_base``)
because it is the only index an image installs from. The release cycle's
candidate lane (`flagos-pypi-<digits>`) is the same Nexus with another repo
path, and a row whose build nodes carry a different Nexus
(build-config.yml ``nexus_overrides``) has to move with it — so the repo name
is substituted into the row's own index, never spelled as a URL by hand.

    python scripts/pypi_lane.py amd-rocm7.2.4 flagos-pypi-230
    -> https://resource.flagos.net/repository/flagos-pypi-230/simple

Empty repo -> empty output (no lane requested, nothing to add to an index pool).

The lane's repo name is itself derived from configs.yaml ``version:`` — see
``lane_repo()`` — so a caller never has to be told which cycle it is in:

    python scripts/pypi_lane.py --lane amd-rocm7.2.4   # install URL for a row
    -> https://resource.flagos.net/repository/flagos-pypi-230/simple

    python scripts/pypi_lane.py --repo
    -> flagos-pypi-230
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_base import rewrite_host  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


def _configs(repo_root: Path = REPO_ROOT) -> dict:
    with open(repo_root / "configs.yaml") as f:
        return yaml.safe_load(f) or {}


def lane_repo(version: str) -> str:
    """The candidate lane for a stack version: 2.3.0 -> flagos-pypi-230.

    The lane is per release cycle, not per patch release: the name is the
    major and minor digits with a trailing 0, so 2.3.0 and 2.3.1 publish into
    the same repo and the lane moves with configs.yaml ``version:`` alone. A
    pre-release suffix (``2.3.0rc1``) belongs to the same cycle and is dropped.
    """
    m = re.match(r"\s*(\d+)\.(\d+)", version)
    if not m:
        raise ValueError(f"lane_repo: '{version}' is not a version")
    return f"flagos-pypi-{m.group(1)}{m.group(2)}0"


def lane_base(
    repo: str, vendor: str, name: str, repo_root: Path = REPO_ROOT, *, rewrite: bool = True
) -> str:
    """`.../repository/<repo>` for the Nexus row `name` builds against.

    The index pages live under it (`<base>/simple/<dist>/`), which is what a
    caller that reads the lane rather than installing from it needs.

    ``rewrite=False`` keeps the public host. A caller that resolves versions
    before the row's node is involved (the matrix job runs on a hosted runner)
    must read the lane there: the inner Nexus is the same service on a name only
    that row's nodes resolve.
    """
    if not repo:
        return ""
    configs = _configs(repo_root)
    base = (configs.get("pypi_base") or "").format(vendor=vendor)
    if not base:
        return ""
    url = re.sub(r"/repository/[^/]+/", f"/repository/{repo}/", base)
    if rewrite:
        url = rewrite_host(url, name, repo_root)
    # str.removesuffix is 3.9+; the build runs this under the self-hosted
    # node's host python, which is 3.7 on the 910B nodes (docs/vendors/ascend.md).
    url = url.rstrip("/")
    return url[: -len("/simple")] if url.endswith("/simple") else url


def lane_url(repo: str, vendor: str, name: str, repo_root: Path = REPO_ROOT) -> str:
    """Index URL for `repo` on the Nexus row `name` builds against.

    ``vendor`` picks the row's index template (configs.yaml ``pypi_base``);
    ``repo`` replaces its repository path.
    """
    base = lane_base(repo, vendor, name, repo_root)
    return f"{base}/simple" if base else ""


def main() -> None:
    argv = sys.argv[1:]
    if argv == ["--repo"]:
        # The cycle's repo name on its own, for callers that publish into it
        # rather than install from it (the wheel lines' plan jobs).
        print(lane_repo(_configs()["version"]))
        return
    if argv[:1] == ["--lane"]:
        # `--lane <backend>`: the index URL of the cycle's lane for that row.
        if len(argv) != 2:
            sys.exit(__doc__)
        backend = argv[1]
        repo = lane_repo(_configs()["version"])
    elif len(argv) == 2:
        backend, repo = argv
    else:
        sys.exit(__doc__)
    vendor = backend.split("-", 1)[0]
    print(lane_url(repo, vendor, backend))


if __name__ == "__main__":
    main()
