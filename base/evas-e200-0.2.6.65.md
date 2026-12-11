## Prerequisites

- **Architecture:** x86_64
- **Chip models:** EVAS E200
- **Host driver:** 2.0.4

## Image contents

### Base image

`ubuntu:24.04`

### System packages

Explicitly installed; the version is the one baked into this image:

- `build-essential` — 12.10ubuntu1
- `ca-certificates` — 20261130ubuntu0.24.04.1
- `cmake` — 3.28.3
- `curl` — 8.5.0
- `g++` — 13.2.0
- `gcc` — 13.2.0
- `git` — 2.43.0
- `libelf1`
- `make` — 4.3
- `pciutils` — 3.10.0
- `unzip` — 6.0
- `vim` — 9.1.0016

### SDK components

- EVAS Epoch SDK 0.2.6.65

## Environment

- `RISCV_HGSS=/opt/evas/base_env/hgss`
- `VISA_PATH=/opt/evas/application/visa`
- `LD_LIBRARY_PATH=/opt/evas/base_env/hgss/lib`
- `PATH=/opt/evas/base_env/hgss/bin:/opt/evas/tools/ev-smi/bin:/opt/evas/tools/ev-qual:$PATH`
- `GLIBC_TUNABLES=glibc.rtld.optional_static_tls=0x40000`

## Launch

Start an interactive shell (works with docker or podman):

```bash
docker run --rm -it \
  --device /dev/ev0 \
  --device /dev/ev1 \
  --device /dev/ev2 \
  --device /dev/ev3 \
  --device /dev/ev_ctrl \
  harbor.baai.ac.cn/flagos-base/flagos-base-evas-e200-0.2.6.65:2.3.0 bash
```

## Verify

Inside the container, confirm the accelerator is visible:

```bash
ev-smi
```

*Last updated: 2026-12-12 01:39:00 · `b0fea5e59256`*
