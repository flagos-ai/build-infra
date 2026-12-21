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
- `EVAS_SDK_ROOT=/opt/evas`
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

*Last updated: 2026-12-12 08:04:00 · `8ffe43a04946`*

## Changelog

### 2.3.0

*2026-12-12 00:06:19*

- Sets `EVAS_SDK_ROOT=/opt/evas` image-wide.

*2026-12-11 23:23:17*

- First delivery: EVAS E200 SDK 0.2.6.65 on Ubuntu 24.04, x86_64.
- The SDK is installed from the vendor's tarball at `/opt/evas`.
  `set_env_hgss.sh` derives its root from `BASH_SOURCE`.
- `libuuid` 1.0.3 provides symbols for the SDK's `libethrt.so`
  to use in a form the distribution's `libuuid1` does not export.
- `GLIBC_TUNABLES` is set image-wide: `libzop.so.0` asks for more
  optional static TLS than glibc 2.39 reserves by default, and
  `import torch_lpu` fails without it.
