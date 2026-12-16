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

"""Native-wheel identity of a vllm-plugin-FL backend.

A backend listed in packaging/vllm/plugin-build.yaml installs the native wheel
its own runtime image built (`0.3.0+maca3.8.1.3`); every other backend installs
the pure-python one (`0.3.0`).

Labels follow the lane. A vendor index carries one flavor per version, so only
the native wheel is labelled there (nvidia is the exception: a single native
row, nothing to disambiguate). A shared lane (`flagos-pypi-<digits>`, the
release cycle's candidate index) carries every flavor at one version, and a
bare `==0.3.0` then resolves to whichever flavor sorts last — another
backend's `.so`. There every wheel is labelled: pure `+py3`, native
`+<label>`, nvidia included.

The pin and the image tag differ: the pin carries the label, the tag carries
the public version only (`public()`).

    python scripts/vllm_plugin.py label  metax-maca3.8.1.3
    python scripts/vllm_plugin.py pin    metax-maca3.8.1.3 0.3.0
    python scripts/vllm_plugin.py pin    "" 0.3.0 --lane flagos-pypi-230
    python scripts/vllm_plugin.py public metax-maca3.8.1.3 0.3.0+maca3.8.1.3
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

PLUGIN_BUILD = (Path(__file__).resolve().parent.parent
                / "packaging" / "vllm" / "plugin-build.yaml")

# Digit-only, so it is never a vendor index.
_SHARED_LANE_RE = re.compile(r"flagos-pypi-\d+$")


def _is_shared_lane(lane: str) -> bool:
    return bool(lane) and bool(_SHARED_LANE_RE.search(lane))


def _is_native(backend: str) -> bool:
    if not backend:
        return False
    with PLUGIN_BUILD.open() as f:
        return backend in ((yaml.safe_load(f) or {}).get("backends") or {})


def _fold(backend: str) -> str:
    """The bare backend name as a PEP 440 local label (dtk26.04 -> dtk26.4)."""
    segs = backend.split("-", 1)[-1].lower().replace("-", ".").split(".")
    return ".".join(str(int(s)) if s.isdigit() else s for s in segs if s)


def label(backend: str, lane: str = "") -> str:
    """The local label this backend's wheel carries on `lane`.

    ``backend`` is "" for the pure-python wheel.
    """
    if _is_shared_lane(lane):
        return _fold(backend) if _is_native(backend) else "py3"
    # nvidia has a single native row on its own index — nothing to disambiguate.
    if not _is_native(backend) or backend.startswith("nvidia-"):
        return ""
    return _fold(backend)


def _labels(backend: str) -> list[str]:
    """Every label this backend's wheel can carry, across all lanes."""
    out = [_fold(backend)] if _is_native(backend) else []
    out.append("py3")
    return out


def pin(backend: str, version: str, lane: str = "") -> str:
    """The version this backend installs from `lane`. Idempotent: a pin may be
    passed back in, which the verify driver does with the cell's own pin."""
    lab = label(backend, lane)
    if not lab or version.endswith((f"+{lab}", f".{lab}")):
        return version
    # A temp version already carries a `+g<sha>.d<date>` label (a second `+` is
    # invalid), so it extends with a `.`; the tag form gets a `+`.
    return f"{version}{'.' if '+' in version else '+'}{lab}"


def public(backend: str, version: str) -> str:
    """The tag-side form: the same version with this backend's label removed.

    Any lane's label, not just the vendor lane's — the image tag never carries
    one, so an RC-lane pin (which nvidia now labels too) also folds back.
    """
    for lab in _labels(backend):
        for sep in ("+", "."):
            if version.endswith(f"{sep}{lab}"):
                return version[: -len(lab) - 1]
    return version


def main() -> None:
    argv = sys.argv[1:]
    lane = ""
    if "--lane" in argv:
        i = argv.index("--lane")
        if i + 1 >= len(argv):
            sys.exit(__doc__)
        lane = argv[i + 1]
        del argv[i:i + 2]
    if len(argv) not in (2, 3) or argv[0] not in ("label", "pin", "public"):
        sys.exit(__doc__)
    form, backend = argv[0], argv[1]
    if form == "label":
        print(label(backend, lane))
    elif form == "pin":
        print(pin(backend, argv[2], lane))
    else:
        print(public(backend, argv[2]))


if __name__ == "__main__":
    main()
