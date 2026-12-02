## Prerequisites

- **Architecture:** aarch64
- **Chip models:** Ascend 910B
- **Host driver:** 26.1.1
- **Container toolkit** *(optional)*: Ascend-docker-runtime >= 6.0.RC3

## Image contents

### Base image

`ubuntu:24.04`

### System packages

Explicitly installed; the version is the one baked into this image:

- `build-essential` — 12.10ubuntu1
- `ca-certificates` — 20260816ubuntu0.24.04.1
- `cmake` — 3.28.3
- `curl` — 8.5.0
- `g++` — 13.2.0
- `gcc` — 13.2.0
- `git` — 2.43.0
- `libelf1`
- `libpython3-dev` — 3.12.3
- `make` — 4.3
- `net-tools` — 2.10
- `pciutils` — 3.10.0
- `python3-pip` — 24.0+dfsg
- `python3.12` — 3.12.3
- `python3.12-dev` — 3.12.3
- `unzip` — 6.0
- `vim` — 9.1.0016

### SDK components

- CANN Toolkit 9.2.1 (aarch64)
- CANN 910B Ops 9.2.1 (aarch64)
- CANN NNAL 9.2.1 (aarch64)

## Launch

**With the container toolkit** *(optional)*:

```bash
docker run --rm -it \
  --privileged \
  --shm-size=1g \
  -e ASCEND_VISIBLE_DEVICES=0,1 \
  harbor.baai.ac.cn/flagos-base/flagos-base-ascend-cann9.2.1:2.3.0 bash
```

**Without a toolkit** — plain docker / podman:

```bash
docker run --rm -it \
  --shm-size=1g \
  --device /dev/davinci0 \
  --device /dev/davinci1 \
  --device /dev/davinci_manager \
  --device /dev/devmm_svm \
  --device /dev/hisi_hdc \
  -v /usr/local/Ascend/driver:/usr/local/Ascend/driver \
  -v /usr/local/dcmi:/usr/local/dcmi \
  -v /usr/local/sbin/npu-smi:/usr/local/sbin/npu-smi \
  harbor.baai.ac.cn/flagos-base/flagos-base-ascend-cann9.2.1:2.3.0 bash
```

## Verify

Inside the container, confirm the accelerator is visible:

```bash
npu-smi info
```

*Last updated: 2026-11-19 21:48:56 · `542bd046173a`*

## Changelog

### 2.3.0

*2026-12-02 03:27:03*

- `bishengir-opt` is the vendor's own 2.0.0 again. The 1.1.0 swap was a
  workaround for the 3.5-line FlagTree wheel, which writes MLIR bytecode
  that 2.0.0 cannot parse (#1929). FlagTree now ships a 3.6-line build
  whose output parses cleanly on the stock toolchain, so the base keeps
  the vendor component and the rest of the 9.2.1 toolchain is unchanged.

*2026-11-19 13:57:27*

- `vendor.sh` no longer overwrites a caller's `PYTHONPATH`: it now
  prepends the SDK paths only when they are absent, keeping any path the
  container was started with (#1866).
- Non-interactive bash loads `vendor.sh` through `BASH_ENV`, so the old
  absolute `export` dropped the caller's entries before Python ever ran
  and broke imports that depended on them.

*2026-11-04 14:05:09*

- Re-push with the OCI provenance labels the first build could not write:
  `org.opencontainers.image.revision`, `.created` and `last-updated`.
- Image content is unchanged. Without the revision label,
  `scripts/base_image_status.py` reports this backend UNKNOWN and cannot
  answer whether the pushed image is behind HEAD.

*2026-11-03 10:55:38*

- First delivery: CANN 9.2.1 — toolkit, the 910B ops package and NNAL — on
  aarch64 ubuntu:24.04.
- Carries python 3.12 rather than 3.11. The torch 2.13.0 / torch_npu 2.13.0
  stack this line exists for is cp312-only.
- The SDK environment is captured into `/etc/profile.d/vendor.sh` at build
  time, so nothing has to be sourced inside the container.
