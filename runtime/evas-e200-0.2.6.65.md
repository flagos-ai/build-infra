## Prerequisites

- **Architecture:** x86_64
- **Chip models:** EVAS E200
- **Host driver:** 2.0.4

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-base/flagos-base-evas-e200-0.2.6.65:2.3.0`

### Python

3.10

### Major Python packages

- `apache-tvm-ffi==0.1.7+lpu`
- `epu==0.7.0+7da0a73c`
- `flag_gems==5.4.0`
- `flagtree==0.8.0+evas3.6`
- `flash-evo==2.6.64`
- `numpy==1.26.4`
- `torch==2.11.0+cpu`
- `torch_c_dlpack_ext==0.1.4+lpu`
- `torch_lpu==2.11.0+tag.cxx11.abi`
- `torchaudio==2.11.0+cpu`
- `torchvision==0.26.0+cpu`

### Choosing a FlagTree version

To use a FlagTree version other than the one above, pass `-e FLAGTREE_VERSION=<version>` to `docker run`, or run `compiler flagtree <version>` in a running container: the wheel is installed into `/opt/flagtree` before the application starts, so no rebuild is needed. Write the full `0.8.0+evas3.6` form to pin one build.

### Choosing a FlagGems version

Pass `-e FLAGGEMS_VERSION=<version>` to `docker run` to install that FlagGems release before the application starts — no rebuild. `-e FLAGGEMS_VERSION=latest` takes the newest build on the **daily** line instead, which leads the next release; it is the newest on that line, not the newest compared to what the image already carries. The wheel is about 13 MB and is fetched once per container. An in-container install keeps the rest of the stack as built, and a request that cannot be met stops the container rather than starting on a different FlagGems.

## Launch

Start an interactive shell (works with docker or podman):

```bash
docker run --rm -it \
  --device /dev/ev0 \
  --device /dev/ev1 \
  --device /dev/ev2 \
  --device /dev/ev3 \
  --device /dev/ev_ctrl \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-evas-e200-0.2.6.65:2.3.0 bash
```

## Verify

Inside the container, confirm the accelerator is visible:

```bash
ev-smi
```

## Changelog

### 2.3.0

*2026-12-29 13:46:26*

- Same-version rebuild of FlagTree `0.8.0+evas3.6` from the latest
  release code (`0.8.0.dev20261229`, Source-Commit `bf5dc045`), carrying
  the `arith.divsi` fix required by the EVAS backend.

*2026-12-29 07:50:59*

- Rebuilds the runtime image for the FlagOS 2.3.0 stack bump: FlagTree 0.8.0, FlagGems 5.5.0, FlagCX 0.15.0.

*2026-12-12 00:12:52*

- Adds `torchvision==0.26.0+cpu` and `torchaudio==2.11.0+cpu`.
- Drops the explicit `packaging` dependency.

*2026-12-11 23:38:39*

- First delivery: the EVAS E200 runtime, Python 3.10.
- Carries the vendor's device stack — `torch_lpu`, `epu`, `flash-evo`,
  `torch_c_dlpack_ext`, `apache-tvm-ffi` — over CPU torch 2.11.0.
- `epu` is there for its `fc-opt` / `fc-translate` MLIR tools; its Python
  side imports `torch_xla`, which is deliberately not installed.
- FlagTree is the compiler: `flagtree==0.8.0+evas3.6` from the vendor
  index, whose evas backend bundles its own Triton 3.6. `flag_gems`
  needs a `triton` to import, and this is the one that also knows the
  device.
- `packaging` is an explicit dependency: `torch_lpu` imports it without
  declaring it.

### 2.3.0rc1

*2026-12-26 10:16:54*

- Candidate image: FlagGems `5.5.0rc1.post20261226` and FlagTree
  `0.8.0rc1.post20261226+evas3.6`, installed from the candidate index.

*2026-12-25 08:37:06*

- Candidate image: FlagGems `5.5.0rc1.post20261225` and FlagTree
  `0.8.0rc1.post20261225+evas3.6`, installed from the candidate index.
