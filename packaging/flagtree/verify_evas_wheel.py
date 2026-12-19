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

"""Gate a FlagTree evas wheel: static checks plus a TTIR lowering smoke test.

Runs after `pip install` of the wheel, from a directory outside the FlagTree
checkout, so what it imports is the wheel and not the source tree.

Written as a file rather than a heredoc in the Containerfile: the evas node's
docker (20.10.8) has no heredoc support in RUN, where a `<<'PY'` body is parsed
as instructions and the build dies before anything is checked.

Upstream's own `third_party/evas/scripts/verify_release_evas.sh` is deliberately
not used. Two of its Stage-1 checks fire on a correct wheel: it rejects
`triton/spec/`, which every FlagTree wheel carries (setup_helper's
SpecPackageHelper declares those seven symlinked specializations for every
backend), and it byte-greps `.so` files for `.debug_info`, a string that
survives in `.strtab` on a Release build whose section table holds no debug
sections -- so its own `strip --strip-debug` step cannot clear it. Its Stage 2
(isolated install + TTIR lowering) is reproduced here in full.
"""

from __future__ import annotations

import glob
import importlib.metadata as md
import os
import sys
import zipfile
from pathlib import Path


def fail(msg: str) -> None:
    sys.exit(f"[evas-gate] ERROR: {msg}")


def main() -> int:
    wheels = glob.glob("/wheels/*.whl")
    if len(wheels) != 1:
        fail(f"expected exactly one wheel in /wheels, found {len(wheels)}")
    wheel = wheels[0]
    zf = zipfile.ZipFile(wheel)
    names = zf.namelist()

    marker = zf.read("triton/FLAGTREE_BACKEND").decode().strip()
    if marker != "evas":
        fail(f"triton/FLAGTREE_BACKEND says {marker!r}")
    if not any(n.startswith("triton/backends/evas/") for n in names):
        fail("the evas backend is missing from the wheel")
    if "triton/backends/evas/LICENSE.FLIR" not in names:
        fail("LICENSE.FLIR is missing from the evas backend")
    if "triton/_C/libtriton.so" not in names:
        fail("libtriton.so is missing")
    leaked = [n for n in names
              if n.startswith(("triton/backends/nvidia/", "triton/backends/amd/"))]
    if leaked:
        fail(f"a foreign backend leaked into the wheel: {leaked[:3]}")

    import triton
    from triton.backends import backends
    from triton.backends.compiler import GPUTarget

    if "evas" not in backends:
        fail(f"triton.backends has no evas: {sorted(backends.keys())}")
    from triton._C.libtriton import evas as libtriton_evas
    if not libtriton_evas.is_evas_available():
        fail("libtriton.evas reports itself unavailable")
    from triton.language.extra.evas import topk  # noqa: F401

    # The daily line publishes under a per-backend name (`flagtree-evas`),
    # while a local build keeps the release name `flagtree`.
    dist = os.environ.get("FLAGTREE_WHEEL_NAME") or "flagtree"
    urls = md.metadata(dist).get_all("Project-URL") or []
    if not any("flagos-ai/flagtree/commit/" in u for u in urls):
        fail(f"the Source-Commit carrier is missing: {urls}")
    version = md.version(dist)
    want = os.environ.get("FLAGTREE_WHEEL_VERSION", "")
    if want and version != want:
        fail(f"wheel version {version} != {want}")

    # Stage 2: lower a TTIR module through the evas frontend and check the
    # result is linalg/memref with no Triton dialect left in it.
    ttir = Path(sys.argv[1])
    compiled = triton.compile(str(ttir), target=GPUTarget("evaca", "epoch100", 0),
                              options={"to_ttsharedir": True})
    lowered = compiled.asm["elf"].decode("utf-8")
    for required in ("linalg.add", "memref.copy", "func.func"):
        if required not in lowered:
            fail(f"lowered IR is missing {required!r}")
    for forbidden in ("tt.", "tts.", "tptr."):
        if forbidden in lowered:
            fail(f"lowered IR still contains {forbidden!r}")

    print(f"[evas-gate] OK {version} triton {triton.__version__} "
          f"backends {sorted(backends.keys())} source {urls[0]} "
          f"lowered {len(lowered)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
