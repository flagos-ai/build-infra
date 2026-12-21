## Prerequisites

- **Architecture:** x86_64
- **Chip models:** MThreads MTT S5000
- **Host driver:** 5.2.0-server
- **Container toolkit** *(optional)*: KUAE Cloud Native Toolkits (MT Container Toolkit) >= 2.1.0; driver 5.3.0 needs mtml >= 2.5.0

## Image contents

### Base image

`ubuntu:22.04`

### System packages

Explicitly installed; the version is the one baked into this image:

- `build-essential` — 12.9ubuntu3
- `ca-certificates` — 20261130ubuntu0.22.04.1
- `cmake` — 3.22.1
- `curl` — 7.81.0
- `g++` — 11.2.0
- `gcc` — 11.2.0
- `git` — 2.34.1
- `libelf1` — 0.186
- `libgfortran5` — 12.3.0
- `libnuma-dev` — 2.0.14
- `libopenmpi-dev` — 4.1.2
- `libpython3-dev` — 3.10.6
- `libstdc++-12-dev` — 12.3.0
- `openmpi-bin` — 4.1.2
- `unzip` — 6.0
- `vim` — 8.2.3995

### SDK components

- MUSA Toolkits 5.2.0
- MCCL 2.4.0
- muDNN 3.4.0

## Environment

- `MUSA_HOME=/usr/local/musa`
- `PATH=/usr/local/musa/bin:${PATH}`
- `LD_LIBRARY_PATH=/usr/local/musa/lib`

## Launch

**With the container toolkit** *(optional)*:

```bash
docker run --rm -it \
  --runtime mthreads \
  --env MTHREADS_VISIBLE_DEVICES=all \
  harbor.baai.ac.cn/flagos-base/flagos-base-mthreads-musa5.2.0:2.3.0 bash
```

**Without a toolkit** — plain docker / podman:

```bash
docker run --rm -it \
  --device /dev/mtgpu.0 \
  --device /dev/dri \
  -v /usr/bin/mthreads-gmi:/usr/bin/mthreads-gmi:ro \
  harbor.baai.ac.cn/flagos-base/flagos-base-mthreads-musa5.2.0:2.3.0 bash
```

## Verify

Inside the container, confirm the accelerator is visible:

```bash
mthreads-gmi
```

*Last updated: 2026-12-21 18:55:22 · `81f8cfe15532`*

## Changelog

### 2.3.0

*2026-12-21 11:07:14*

- Adds `libstdc++-12-dev`: the driver's dkms installs `gcc-12`, so the
  MUSA `mcc` (clang 14) looks for GCC 12's C++ headers while the image
  only had GCC 11's (`g++`), and `<cmath>` is not found. Without it the
  runtime's `torchada` C++ extension (`musa_ops.mu`, `rope.mu`) fails to
  compile.
- The driver install no longer pulls in `linux-headers-generic`: that
  came from dkms's Recommends, and the driver source no longer compiles
  against the archive's current headers, which broke the driver step.
  The kernel module belongs on the host; its userspace is unchanged.

*2026-10-14 05:50:08*

- Rebuilt to carry the new stack-wide tag; nothing in this layer changed.

### 2.2.0

*2026-09-17 03:36:09*

- Rebuilt to carry the new stack-wide tag; nothing in this layer changed.

### 2.1.2

*2026-08-14 14:17:46*

- First delivery: MUSA 5.2.0 with MCCL 2.4.0 and muDNN 3.4.0 on
  ubuntu:22.04, alongside the RC4.3.6 line.
- The vendor's driver is installed from its own `.deb`, so the device's
  userspace comes from the container, and the build toolchain, OpenMPI and
  the Python development headers are installed beside the SDK.
