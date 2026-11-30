## Prerequisites

- **Applicable platform:** Aliyun PAI-DSW
- **Architecture:** x86_64
- **Chip models:** T-Head ZW810E
- **Host driver:** 1.3.2

## Image contents

### Base image

`egslingjun-registry.cn-wulanchabu.cr.aliyuncs.com/egslingjun/ppu:sdk2.2.1-cuda13.0-ubuntu24-py312-20261123`

### System packages

Explicitly installed; the version is the one baked into this image:

- `cmake` — 3.28.3
- `libjpeg-turbo8` — 2.1.5
- `libpng16-16t64` — 1.6.43
- `libpython3-dev` — 3.12.3

### SDK components

- PPU SDK 2.2.1 (x86_64)

## Launch

Start an interactive shell (works with docker or podman):

```bash
docker run --rm -it \
  --privileged \
  --shm-size=512g \
  --ipc host \
  --network host \
  -v /dev:/dev \
  harbor.baai.ac.cn/flagos-base/flagos-base-thead-ppu2.2.1:2.3.0 bash
```

## Verify

Inside the container, confirm the accelerator is visible:

```bash
ppu-smi
```

*Last updated: 2026-11-28 21:29:55 · `7386083ca461`*

## Changelog

### 2.3.0

*2026-11-30 06:53:17*

- The pccl nccl wrapper gets a `lib64 -> lib` symlink. Its libraries ship
  under `lib/`, while CUDA-era build recipes derive `<ccl_home>/lib64`;
  FlagCX's ppu makefile is one, and it cannot be overridden from outside
  (its setup.py forwards only CCL_HOME to make). Nothing else changes.

*2026-11-28 13:36:34*

- First delivery: T-Head PPU 2.2.1 on Ubuntu 24.04, x86_64.
- The layer is vendored, not installed: T-Head ships the PPU SDK only
  inside their own images. This line takes the official 灵骏 SDK image
  (`egslingjun/ppu:sdk2.2.1-cuda13.0-ubuntu24-py312`), which is a
  different registry and a different SDK from the 2.1.0 line's PAI-DSW
  training image — the two lines are not interchangeable.
- The vendor image sets no pip index, so `PIP_INDEX_URL` points at the
  stack mirror. cmake, libpython3-dev and the two codec libraries
  (libjpeg-turbo8, libpng16-16t64) are added: the image ships the
  compiler but none of them, and the app layer, C++ extensions and
  torchvision.io need them.
