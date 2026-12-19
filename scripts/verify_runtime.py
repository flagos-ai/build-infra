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

"""Verify a runtime image: import torch, triton, flag_gems, and run
flag_gems.use_gems() with a simple add operator — plus flagcx on the images
whose `deps:` pin it.

Pulls the image from Harbor and runs the verification command inside it
with the appropriate per-vendor docker run flags.  Designed primarily
for interactive use on self-hosted runner nodes.

Usage: python scripts/verify_runtime.py <backend-name>
       python scripts/verify_runtime.py nvidia-cuda13.3
       python scripts/verify_runtime.py all         # every backend listed in images.yaml
       python scripts/verify_runtime.py --image REF <backend-name>

--image verifies REF instead of the ref images.yaml names, and does not pull: it
is for the image a build has just produced locally, before it is pushed — the
only moment at which a broken image can still be kept off the registry. The ref
is tagged under the same name the push would use, and the image name is the only
thing this script takes from images.yaml.
"""

import argparse
import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_flags import docker_flags  # noqa: E402

# Verification script run inside the container via bash heredoc.
# Checks: import torch, import triton, import flag_gems, use_gems + add op.
# Each step is independently try/except'd; failures are collected.
VERIFY_SCRIPT = r'''import sys
tests = []
# 1. import torch
try:
    import torch
    tests.append('torch OK ' + torch.__version__)
except Exception as e:
    tests.append('torch FAIL: ' + str(e))

# 2. import triton
try:
    import triton
    tests.append('triton OK ' + str(getattr(triton, '__version__', '?')))
except Exception as e:
    tests.append('triton FAIL: ' + str(e))

# 3. import flag_gems
try:
    import flag_gems
    tests.append('flag_gems OK ' + flag_gems.__version__)
except Exception as e:
    tests.append('flag_gems FAIL: ' + str(e))

# 4. use_gems + add op
try:
    flag_gems.use_gems()
    a = torch.randn(2, 3)
    b = a + a
    tests.append('use_gems+add OK shape=' + str(list(b.shape)))
except Exception as e:
    tests.append('use_gems+add FAIL: ' + str(e))

CHECK_FLAGCX

CHECK_TBE

# 7. python3-config — CPython extensions built by a downstream project's
#    setup.py (Megatron's compile_helpers) shell out to it, so a venv that
#    cannot answer is a build-time failure for the user, not a nicety. It
#    must also print an include dir that actually holds Python.h: a symlink
#    into the relocatable venv reports /flagos/include, which does not.
import subprocess
try:
    suffix = subprocess.check_output(
        ['python3-config', '--extension-suffix'], text=True, stderr=subprocess.STDOUT
    ).strip()
    includes = subprocess.check_output(
        ['python3-config', '--includes'], text=True, stderr=subprocess.STDOUT
    ).split()
    import os
    dirs = [f[2:] for f in includes if f.startswith('-I')]
    missing = [d for d in dirs if not os.path.isfile(os.path.join(d, 'Python.h'))]
    if missing:
        tests.append('python3-config FAIL: Python.h not under ' + ' '.join(missing))
    else:
        tests.append('python3-config OK ' + suffix)
except Exception as e:
    tests.append('python3-config FAIL: ' + str(e))

for t in tests:
    print(t)
if any('FAIL' in t for t in tests):
    sys.exit(1)
'''

# Only the rows whose `deps` pin flagcx carry it, so the check is spliced in for
# those and is a no-op elsewhere. It asserts the wheel the image installs is the
# one that loads alongside FlagGems, which is the pairing a flagcx wheel's own
# line cannot see: that line builds and checks before this runtime exists.
FLAGCX_CHECK = r"""# 5. import flagcx — this image pins a flagcx wheel, so this is the pairing
#    (flagcx + FlagGems + the compilers) a user's install actually gets.
try:
    import importlib.metadata as _md
    import flagcx
    import flagcx.api
    tests.append('flagcx OK ' + _md.version('flagcx'))
except Exception as e:
    tests.append('flagcx FAIL: ' + str(e))
"""

# tbe is the Ascend operator compiler; CANN does not declare its load-time deps,
# so the op path is dead while everything above it looks healthy.
TBE_CHECK = r"""# 6. import tbe — its own dependencies are undeclared upstream
try:
    import tbe
    tests.append('tbe OK')
except Exception as e:
    tests.append('tbe FAIL: ' + str(e))
"""


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("backend", help="backend name, or 'all' for images.yaml")
    ap.add_argument(
        "--image",
        metavar="REF",
        help="verify this ref instead of images.yaml's, without pulling it "
             "(a just-built local image)",
    )
    args = ap.parse_args()

    images = yaml.safe_load(
        (REPO_ROOT / "docs" / "data" / "images.yaml").read_text()
    )
    build_cfg = yaml.safe_load(
        (REPO_ROOT / ".github" / "build-config.yml").read_text()
    )

    # Resolve backend names.
    target = args.backend
    all_names = [b["name"] for b in images.get("backends", [])]
    if target == "all":
        if args.image:
            sys.exit("--image verifies one image, so it takes a backend, not 'all'")
        names = all_names
        print(f"Verifying all {len(names)} runtime backends...")
    else:
        names = [target] if target in all_names else []
        if not names:
            sys.exit(f"'{target}' not in images.yaml")

    failed = []
    for name in names:
        entry = next(b for b in images.get("backends", []) if b["name"] == name)
        image = args.image or entry["runtime"]["image"]
        vendor = name.split("-")[0]

        # Per-vendor docker run flags — the single reader (scripts/run_flags.py)
        # owns the toolkit-over-raw choice and the toolkit_cmd distinction.
        flags = docker_flags(vendor, build_cfg.get("run") or {})

        # Stream output directly to the terminal so self-hosted runners capture
        # it in the job log — capture_output can drop it when GitHub API
        # connectivity is unreliable.
        print(f"::group::{name} — verify runtime ({image})")
        if args.image:
            # A ref given here came from the build that produced it, so a pull
            # would either replace it with the last push of that tag or fail on
            # a tag no registry holds yet.
            print(f"  Using the local image {image}...")
            if subprocess.run(
                ["docker", "image", "inspect", image], capture_output=True
            ).returncode != 0:
                print(f"  ❌ no such local image (nothing was built?)")
                print("::endgroup::")
                failed.append(name)
                continue
        else:
            print(f"  Pulling {image}...")
            pr = subprocess.run(["docker", "pull", image])
            if pr.returncode != 0:
                print(f"  ❌ docker pull failed (exit {pr.returncode})")
                print("::endgroup::")
                failed.append(name)
                continue

        # Pipe the verification script via bash heredoc so multi-line
        # try/except blocks work (python3 -c can't do that on one line).
        # The flagcx check is spliced in only where the image pins the wheel;
        # anywhere else `import flagcx` proving nothing is the failure mode.
        pins_flagcx = any(
            (p.get("pkg") or "").split("==")[0] == "flagcx"
            for p in (entry["runtime"].get("packages") or [])
        )
        # ascend only: tbe is the part whose deps CANN leaves undeclared.
        runs_tbe = name.startswith("ascend-")
        script = VERIFY_SCRIPT.replace(
            "CHECK_FLAGCX", FLAGCX_CHECK if pins_flagcx else ""
        ).replace(
            "CHECK_TBE", TBE_CHECK if runs_tbe else ""
        )
        cmd = ["docker", "run"] + flags + ["--rm", image,
               "bash", "-c", f"python3 << 'PYEOF'\n{script}\nPYEOF"]
        print(f"  Verifying...")
        r = subprocess.run(cmd)
        print("::endgroup::")

        if r.returncode != 0:
            print(f"  ❌ {name}: verification FAILED (exit {r.returncode})")
            failed.append(name)
        else:
            print(f"  ✅ {name}: ALL {5 + int(pins_flagcx) + int(runs_tbe)} checks passed")

    if failed:
        print(f"\n{len(failed)} FAILED: {' '.join(failed)}")
        sys.exit(1)
    print(f"\nAll {len(names)} backends passed.")


if __name__ == "__main__":
    main()
