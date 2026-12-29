## Prerequisites

- **Architecture:** x86_64
- **Chip models:** T-Head ZW810E
- **Host driver:** 1.3.2

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-base/flagos-base-thead-ppu2.2.1:2.3.0`

### Python

3.12

### Major Python packages

- `flag_gems==5.4.0`
- `flagcx==0.14.1+ppu2.2.1`
- `flagtree==0.7.1+ppu3.6`
- `numpy==1.26.4`
- `torch==2.13.0+v0.2.0.ppu2.2.1`
- `torchaudio==2.11.0+v0.1.0.ppu2.2.0`
- `torchvision==0.28.0+v0.1.0.ppu2.2.0`
- `triton==3.7.1+v0.1.0.ppu2.2.0` *(alternative)*

### Switch compiler

This image includes both FlagTree (default) and Triton. To switch, run `compiler triton` inside the container. Use `compiler flagtree` to switch back, or `compiler` to check the active compiler.

### Choosing a FlagTree version

To use a FlagTree version other than the one above, pass `-e FLAGTREE_VERSION=<version>` to `docker run`, or run `compiler flagtree <version>` in a running container: the wheel is installed into `/opt/flagtree` before the application starts, so no rebuild is needed. Write the full `0.7.1+ppu3.6` form to pin one build.

### Choosing a FlagGems version

Pass `-e FLAGGEMS_VERSION=<version>` to `docker run` to install that FlagGems release before the application starts — no rebuild. `-e FLAGGEMS_VERSION=latest` takes the newest build on the **daily** line instead, which leads the next release; it is the newest on that line, not the newest compared to what the image already carries. The wheel is about 13 MB and is fetched once per container. An in-container install keeps the rest of the stack as built, and a request that cannot be met stops the container rather than starting on a different FlagGems.

## Launch

Start an interactive shell (works with docker or podman):

```bash
docker run --rm -it \
  --privileged \
  --shm-size=512g \
  --ipc host \
  --network host \
  -v /dev:/dev \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-thead-ppu2.2.1:2.3.0 bash
```

## Verify

Inside the container, confirm the accelerator is visible:

```bash
ppu-smi
```

## Changelog

### 2.3.0rc1

*2026-12-19 08:36:58*

- Candidate image: FlagGems `5.5.0rc1.post20261219` and FlagTree
  `0.8.0rc1.post20261219+ppu3.6`, installed from the candidate index.

### 2.3.0

*2026-12-29 07:52:46*

- Rebuilds the runtime image for the FlagOS 2.3.0 stack bump: FlagTree 0.8.0, FlagGems 5.5.0, FlagCX 0.15.0.

*2026-12-09 13:55:15*

- Adds `python3-config` to `/flagos/bin`.

*2026-11-30 09:24:25*

- flagcx 0.14.1+ppu2.2.1 joins the runtime deps, as every other backend
  carries its own build in this layer.

*2026-11-30 07:06:01*

- Rebuilt on the base image that adds a `lib64 -> lib` symlink to the pccl
  nccl wrapper. Nothing else changes.

*2026-11-30 06:12:10*

- FlagTree moves from 0.7.0+ppu3.6 to 0.7.1+ppu3.6. It is the default
  compiler; triton 3.7.1+v0.1.0.ppu2.2.0 stays the fallback, unchanged.

*2026-11-29 05:35:25*

- Rebuilt because the first delivery shipped a CUDA torch: the pins were
  bare versions, so pip took the public `2.13.0` (which reports
  `+cu130`) over this index's `2.13.0+v0.2.0.ppu2.2.1`. That torch
  cannot drive the PPU — `torch.cuda.is_available()` was False.
- Every pin now carries its local tag (torch, torchvision, torchaudio and
  triton), so only `flagos-pypi-thead` can satisfy them. The four wheels
  are on that index, renamed from the vendor's build-tag filenames to the
  versions their metadata declares.
- Nothing else about the image changes.

*2026-11-28 14:43:48*

- First delivery on the PPU SDK 2.2.1 base: python 3.12, torch 2.13.0,
  torchvision 0.28.0, torchaudio 2.11.0, FlagGems 5.4.0 and FlagTree
  0.7.0+ppu3.6.
- Triton is the fallback compiler and what an upper-layer
  `Requires-Dist: triton` resolves to: 3.7.1 installs as
  3.7.1+v0.1.0.ppu2.2.0 and coexists with torch 2.13.0. FlagTree stays
  the default compiler.
- torchvision is what the multimodal path decodes and transforms images
  through; it and torchaudio resolve only against torch 2.13 here —
  paired with 2.10 the vendor's selector rejected every candidate.
