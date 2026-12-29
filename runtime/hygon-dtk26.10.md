## Prerequisites

- **Architecture:** x86_64
- **Chip models:** Hygon BW1000
- **Host driver:** 6.4.2-V2.1.0
- **Container toolkit** *(optional)*: dcu-container-toolkit >= 1.3.0

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-base/flagos-base-hygon-dtk26.10:2.3.0`

### Python

3.12

### Major Python packages

- `amdsmi==7.0.2`
- `apex==1.7.0+dtk2610.torch2130.2610221147.gfa848d`
- `flag_gems==5.4.0`
- `flagcx==0.14.1+dtk2610`
- `flagtree==0.7.1a1+hcu3.6`
- `flash_attn==2.8.4+dtk2610.torch2130.2612011409.g42325a`
- `numpy==1.26.4`
- `torch==2.13.0+dtk2610.2610261432.gefb4e1`
- `torchaudio==2.11.0+dtk2610.torch2130.2610221109.g1da530`
- `torchvision==0.28.0+dtk2610.torch2130.2610212003.gac691b`
- `triton==3.7.0+dtk2610.torch2120.2611032029.g56f888` *(alternative)*

### Switch compiler

This image includes both FlagTree (default) and Triton. To switch, run `compiler triton` inside the container. Use `compiler flagtree` to switch back, or `compiler` to check the active compiler.

### Choosing a FlagTree version

To use a FlagTree version other than the one above, pass `-e FLAGTREE_VERSION=<version>` to `docker run`, or run `compiler flagtree <version>` in a running container: the wheel is installed into `/opt/flagtree` before the application starts, so no rebuild is needed. Write the full `0.7.1a1+hcu3.6` form to pin one build.

### Choosing a FlagGems version

Pass `-e FLAGGEMS_VERSION=<version>` to `docker run` to install that FlagGems release before the application starts — no rebuild. `-e FLAGGEMS_VERSION=latest` takes the newest build on the **daily** line instead, which leads the next release; it is the newest on that line, not the newest compared to what the image already carries. The wheel is about 13 MB and is fetched once per container. An in-container install keeps the rest of the stack as built, and a request that cannot be met stops the container rather than starting on a different FlagGems.

## Launch

**With the container toolkit** *(optional)*:

```bash
docker run --rm -it \
  -e DCU_VISIBLE_DEVICES=all \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-hygon-dtk26.10:2.3.0 bash
```

**Without a toolkit** — plain docker / podman:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/mkfd \
  --device /dev/dri \
  --group-add video \
  -v /opt/hyhal:/opt/hyhal \
  --security-opt seccomp=unconfined \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-hygon-dtk26.10:2.3.0 bash
```

## Verify

Inside the container, confirm the accelerator is visible:

```bash
hy-smi
```

## Changelog

### 2.3.0rc1

*2026-12-19 08:49:24*

- Candidate image: FlagGems `5.5.0rc1.post20261219` and FlagTree
  `0.8.0rc1.post20261219+hcu3.6`, installed from the candidate index.

### 2.3.0

*2026-12-29 08:08:51*

- Rebuilds the runtime image for the FlagOS 2.3.0 stack bump: FlagTree 0.8.0, FlagGems 5.5.0, FlagCX 0.15.0.

*2026-12-09 10:58:26*

- Adds `python3-config` to `/flagos/bin`.

*2026-12-06 11:42:17*

- Rebuilt on the current base image, which keeps `vendor.sh` working
  under `set -u`: the `PYTHONPATH` guard reads the variable as
  `${PYTHONPATH:-}`, so a shell started with `-u` no longer aborts with
  `PYTHONPATH: unbound variable` before it runs its own command.
- Moves to `flash_attn==2.8.4+dtk2610.torch2130.2612011409.g42325a`.

*2026-11-19 15:54:12*

- Rebuilt on the current base image, which no longer lets `vendor.sh`
  overwrite a caller's `PYTHONPATH` (#1882).

*2026-11-19 13:32:42*

- Adds `amdsmi==7.0.2` to this backend's runtime dependencies, so torch's
  cuda monitoring calls work. `hy-smi` exposes no Python API and the
  driver's amdsmi tree at `/opt/hyhal/share/smi` is a host mount the
  image never installs, so the import was missing entirely.

*2026-11-16 13:29:04*

- FlagTree moves to `0.7.1a1+hcu3.6`, which is the first ref whose hcu
  kernels emit the i64 `numRecords` in `llvm.amdgcn.make.buffer.rsrc` that
  this base image's clang-18 (the `5f9d5e` aillvm build) parses. Under
  `0.7.0+hcu3.6` every kernel failed to compile with
  `Intrinsic has incorrect argument type`.
- The wheel is built on the `hcu-dtk2610` builder, which now stages the
  `188a510` LLVM tree that ref names, the `libdushmem_device_gfx936.bc`
  bitcode its `hcu.py` copies into `/opt/dtk/dushmem/lib/`, and `libzstd-dev`
  that tree's CMake exports require.

*2026-11-10 09:27:16*

Rebuild to ship the current in-image helper script: the `compiler` script's pip installs now honour a pip cache mounted at `PIP_CACHE_DIR` instead of re-downloading the wheel every time (#1709).

*2026-11-04 11:53:19*

- Vendor triton moves to `3.7.0+dtk2610.torch2120.2611032029.g56f888`: its
  `nvidia` driver no longer claims the device, so `hcu` is the only active
  driver and Triton is no longer disabled at startup. Under the previous
  `torch2130` build both `amd`/`nvidia` probing and the DTK CUDA stub left
  two drivers active, so every serve fell back to the V1 model runner.
- The wheel declares no `torch` requirement, so it installs without
  dragging a second torch into the DEPS step.

*2026-11-01 02:02:26*

- First release of this backend's runtime image: python 3.12 with the DTK
  26.10 torch closure (torch 2.13.0, torchvision 0.28.0, torchaudio 2.11.0,
  apex 1.7.0, flash_attn 2.8.4, numpy 1.26.4), FlagTree 0.7.0+hcu3.6 and
  FlagGems 5.4.0, above the 26.10 base image.
- flagcx==0.14.1+dtk2610 is now a runtime dependency: FlagTree resolves
  libflagcx.so to the package's copy instead of the one triton/_C bundles.
