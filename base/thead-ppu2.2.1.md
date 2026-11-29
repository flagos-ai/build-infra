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
