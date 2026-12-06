## Prerequisites

- **Architecture:** x86_64
- **Chip models:** Hygon BW1000
- **Host driver:** 6.3.30-V1.4.1a
- **Container toolkit** *(optional)*: dcu-container-toolkit >= 1.3.0

## Image contents

### Base image

`ubuntu:24.04`

### System packages

Explicitly installed; the version is the one baked into this image:

- `build-essential` — 12.10ubuntu1
- `ca-certificates` — 20260816ubuntu0.24.04.2
- `cmake` — 3.28.3
- `curl` — 8.5.0
- `g++` — 13.2.0
- `gcc` — 13.2.0
- `git` — 2.43.0
- `libdrm-amdgpu1` — 2.4.125
- `libdw1`
- `libelf1`
- `libgfortran5` — 14.2.0
- `libgoogle-glog0v6t64` — 0.6.0
- `libnuma1` — 2.0.18
- `libpciaccess0` — 0.17
- `pciutils` — 3.10.0
- `unzip` — 6.0
- `vim` — 9.1.0016

### SDK components

- Hygon DTK 26.04
- Hygon DTK LLVM

## Launch

**With the container toolkit** *(optional)*:

```bash
docker run --rm -it \
  -e DCU_VISIBLE_DEVICES=all \
  harbor.baai.ac.cn/flagos-base/flagos-base-hygon-dtk26.04:2.3.0 bash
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
  harbor.baai.ac.cn/flagos-base/flagos-base-hygon-dtk26.04:2.3.0 bash
```

## Verify

Inside the container, confirm the accelerator is visible:

```bash
hy-smi
```

*Last updated: 2026-12-06 16:17:21 · `2e0be36a0889`*

## Changelog

### 2.3.0

*2026-12-06 08:22:38*

- `vendor.sh` no longer aborts a shell that runs with `set -u`: the
  `PYTHONPATH` guard reads the variable as `${PYTHONPATH:-}`, so an unset
  one no longer stops the shell before the guard can prepend the SDK
  paths. Every `bash -u` in the image was exposed to this, because
  non-interactive bash loads `vendor.sh` through `BASH_ENV`.

*2026-11-19 13:58:04*

- `vendor.sh` no longer overwrites a caller's `PYTHONPATH`: it now
  prepends the SDK paths only when they are absent, keeping any path the
  container was started with (#1866).
- Non-interactive bash loads `vendor.sh` through `BASH_ENV`, so the old
  absolute `export` dropped the caller's entries before Python ever ran
  and broke imports that depended on them.

*2026-11-24 14:37:16*

- The aillvm tree is now the `dtk_llvm-1.0.0+dtk2604...5f9d5e` build, in
  the SDK root in place of the bare `dtk_llvm.run`. Both compilers need it:
  FlagTree 0.7.1a1 emits an i64 `make.buffer.rsrc` numRecords and triton
  3.6.0 passes `-amdgpu-disable-backoff-barrier=false`, and the bare
  tree's clang-18 rejects both.

*2026-10-27 02:02:24*

- `libgoogle-glog0v6t64` is installed for the `libglog.so.1` soname: torch's
  c10 headers make an extension build link glog (`C10_USE_GLOG`) and DTK
  ships no such library, so `import vllm_fl._C` failed and this backend's
  application layer could not load its native plugin.

### 2.2.0

*2026-09-17 01:20:40*

- Rebuilt to carry the new stack-wide tag; nothing in this layer changed.

### 2.1.2

*2026-08-16 03:44:50*

- First delivery: Hygon DTK 26.04 with the DTK LLVM toolchain on
  ubuntu:24.04. The DTK build is the Ubuntu 22.04 one — there is no 24.04
  release — and the image takes the newer base for the libstdc++ FlagTree
  needs.
- The DTK LLVM package ships in it — the toolchain FlagTree's DCU backend
  builds against.
- `libnuma1`, `libgfortran5`, `libdrm-amdgpu1`, `libdw1`, `libelf1` and
  `libpciaccess0` carry the userspace the torch build and the DCU detection
  path need.
- The SDK environment is captured into `/etc/profile.d/vendor.sh` at build
  time; `env.sh` runs under bash because it finds DTKROOT through
  `BASH_SOURCE[0]`, which dash does not support.
