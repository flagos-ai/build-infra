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
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_base import rewrite_host  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


def lane_url(repo: str, vendor: str, name: str, repo_root: Path = REPO_ROOT) -> str:
    """Index URL for `repo` on the Nexus row `name` builds against.

    ``vendor`` picks the row's index template (configs.yaml ``pypi_base``);
    ``repo`` replaces its repository path.
    """
    if not repo:
        return ""
    with open(repo_root / "configs.yaml") as f:
        configs = yaml.safe_load(f) or {}
    base = (configs.get("pypi_base") or "").format(vendor=vendor)
    if not base:
        return ""
    url = re.sub(r"/repository/[^/]+/", f"/repository/{repo}/", base)
    return rewrite_host(url, name, repo_root)


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    backend, repo = sys.argv[1], sys.argv[2]
    vendor = backend.split("-", 1)[0]
    print(lane_url(repo, vendor, backend))


if __name__ == "__main__":
    main()
