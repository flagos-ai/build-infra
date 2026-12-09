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
the pure-python one (`0.3.0`). The label is what keeps the install honest: on
one index a bare `==0.3.0` resolves to whichever local build is newest, which
may be another backend's `.so`. nvidia is the exception — a single native
backend on its index (cuda12.8 retired), so its wheel carries no label.

LABELS FOLLOW THE LANE. A per-vendor index carries one flavor per version, so
only the native wheel needs a label there. A shared lane — the release cycle's
candidate index (`flagos-pypi-230`), where every backend and the pure wheel
publish at one version — carries all of them, and a bare `==0.3.0` then
resolves to whichever flavor sorts last (measured: cp312 picked `+xre5.37.1`,
cp310 `+dtk26.4`). So on a shared lane every wheel is labelled: the pure wheel
`+py3` (backend ""), a native wheel `+<the backend's own label>` — nvidia's
included, since the label is no longer the vendor index's job. A vendor lane
behaves exactly as before.

The pin and the image tag are deliberately different: the pin carries the
label, the tag carries the public version only — the repository segment already
names the backend, and a label in the suffix breaks the two consumers that
parse it (the verify driver's pin recovery, the record step's plugin-commit
drift gate). Shared by the wheel build, the app build, the docs pages and the
verify driver, so the two forms cannot drift.

    python scripts/vllm_plugin.py label  metax-maca3.8.1.3
    python scripts/vllm_plugin.py pin    metax-maca3.8.1.3 0.3.0
    python scripts/vllm_plugin.py pin    "" 0.3.0 --lane flagos-pypi-230
    python scripts/vllm_plugin.py public metax-maca3.8.1.3 0.3.0+maca3.8.1.3
"""

import re
import sys
from pathlib import Path

import yaml

PLUGIN_BUILD = (Path(__file__).resolve().parent.parent
                / "packaging" / "vllm" / "plugin-build.yaml")

# A lane that carries every flavor at one version: the release cycle's candidate
# index. Digit-only, so it is never a vendor index.
_SHARED_LANE_RE = re.compile(r"flagos-pypi-\d+$")


def _is_shared_lane(lane: str) -> bool:
    return bool(lane) and bool(_SHARED_LANE_RE.search(lane))


def _is_native(backend: str) -> bool:
    if not backend:
        return False
    with PLUGIN_BUILD.open() as f:
        return backend in ((yaml.safe_load(f) or {}).get("backends") or {})


def _fold(backend: str) -> str:
    """The bare backend name as a PEP 440 local label (dtk26.04 -> dtk26.4).

    The vendor prefix is dropped — on a vendor lane the index already names the
    vendor. Hand-rolled because the docs pipeline installs pyyaml and nothing
    else.
    """
    segs = backend.split("-", 1)[-1].lower().replace("-", ".").split(".")
    return ".".join(str(int(s)) if s.isdigit() else s for s in segs if s)


def label(backend: str, lane: str = "") -> str:
    """The local label this backend's wheel carries on `lane`.

    ``backend`` is "" for the pure-python wheel. On a vendor lane: "" for a
    pure wheel and for nvidia, the folded backend name otherwise. On a shared
    lane: "py3" for the pure wheel, the folded backend name for every native
    row (nvidia included).
    """
    if _is_shared_lane(lane):
        return _fold(backend) if _is_native(backend) else "py3"
    # nvidia retired cuda12.8: a single native backend on flagos-pypi-nvidia,
    # nothing to disambiguate, so its wheel carries no label there.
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
    # invalid), so the label extends it with a `.`; the tag form gets a `+`.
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
