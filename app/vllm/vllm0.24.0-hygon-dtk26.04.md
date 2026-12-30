## Prerequisites

- **Architecture:** x86_64
- **Chip models:** Hygon BW1000
- **Host driver:** 6.3.30-V1.4.1a
- **Container toolkit** *(optional)*: dcu-container-toolkit >= 1.3.0

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-runtime/flagos-runtime-hygon-dtk26.04:2.3.0`

### Python

3.10

### Application package

`vllm==0.24.0+flagos`


`vllm-plugin-fl==0.3.1`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/vllm0.24.0-hygon-dtk26.04:2.3.0-0.3.1`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/vllm0.24.0-hygon-dtk26.04:2.3.0-0.3.1
```

The commands below include the extra `docker run` options this backend recommends for this image.

The two approaches below are alternatives — pick the one that matches how your host runs containers:

### With the container toolkit

Start an interactive shell:

```bash
docker run --rm -it \
  -e DCU_VISIBLE_DEVICES=all \
  --ipc=host \
  --cap-add=SYS_PTRACE \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  -e DCU_VISIBLE_DEVICES=all \
  --ipc=host \
  --cap-add=SYS_PTRACE \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  -e DCU_VISIBLE_DEVICES=all \
  --ipc=host \
  --cap-add=SYS_PTRACE \
  $IMG vllm-serve --model <path> --port 9000
```

### Without a toolkit — plain docker / podman

Start an interactive shell:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/mkfd \
  --device /dev/dri \
  --group-add video \
  -v /opt/hyhal:/opt/hyhal \
  --security-opt seccomp=unconfined \
  --ipc=host \
  --cap-add=SYS_PTRACE \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/mkfd \
  --device /dev/dri \
  --group-add video \
  -v /opt/hyhal:/opt/hyhal \
  --security-opt seccomp=unconfined \
  --ipc=host \
  --cap-add=SYS_PTRACE \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/mkfd \
  --device /dev/dri \
  --group-add video \
  -v /opt/hyhal:/opt/hyhal \
  --security-opt seccomp=unconfined \
  --ipc=host \
  --cap-add=SYS_PTRACE \
  $IMG vllm-serve --model <path> --port 9000
```

## Changelog

### 2.3.0-0.3.1

*2026-12-30 10:53:56*

- Bump the vllm-plugin-FL wheel from 0.3.0 to the 0.3.1 release for the vllm 0.24.0 app layer; rebuild and re-verify on the 2.3.0 runtime stack.

### 2.3.0-0.3.0

*2026-11-25 06:07:21*

- Rebuilt on the current runtime, which moved this backend to torch 2.10.0, triton 3.6.0 and FlagTree 0.7.1a1+hcu3.6 (FlagOS 2.3.0 stack); the base now carries a single aillvm tree that both compilers use.
- Reinstalls the native plugin wheel `0.3.0+dtk26.4` against that torch, so `vllm_fl._C` keeps providing a real `weak_ref_tensor` and cudagraph capture does not leak VRAM per graph.

*2026-10-27 05:18:35*

- The runtime introduces two container-start flags,
  `-e FLAGTREE_VERSION=<ver|latest>` and `-e FLAGGEMS_VERSION=<ver|latest>`,
  which override the compiler and FlagGems versions baked into the image. A
  request that cannot be honoured stops the container instead of letting it
  run on another version.
- flagcx 0.14.0 is now a runtime dependency, pinned as
  flagcx==0.14.0+dtk2604.
- The runtime re-asserts the venv prefix after this vendor's SDK env assigns
  PATH absolutely; `pip` otherwise resolved to the system interpreter, or to
  none.
- This backend installs the native plugin build `0.3.0+dtk26.4`: it
  carries `vllm_fl._C` and registers `weak_ref_tensor` on the CUDA
  dispatch key, without which vLLM's cudagraph capture leaks VRAM
  per captured graph.

### 2.2.0-0.3.0

*2026-09-28 14:03:48*

The 0.24.0 line moves to the vllm-plugin-FL formal release v0.3.0 (tag = commit f105277). The plugin now ships as the release version (vllm-plugin-fl==0.3.0, one py3-none-any wheel, sha adf5a9e3...451f62, on every vendor index) instead of the v0.3.0-rc2.post2 delivery tag. Same stack and app pins as the rc2.post2 image it replaces; the only delta is the formal release of the same code.

### 2.2.0-0.3.0rc2.post2

*2026-09-20 09:55:10*

This moves the image from v0.3.0-rc2.post1 onto post2, taking the eight commits merged since — the 0.24.0 backend ports among them. Rebuilt on the FlagOS 2.2.0 stack, whose base and runtime carry FlagGems 5.4.0-rc2.post3, and on the vllm-plugin-FL release tag v0.3.0-rc2.post2 (0891073, head of 0.3.0-rc2): the plugin comes from a released tag rather than a pre-merge commit — an immutable pin, and one wheel served by every vendor index.

### 2.1.2-0.3.0rc2.post1_gc9bbcf0.d20260914

*2026-09-14 03:48:46*

Rebuild on the vllm-plugin-FL v0.3.0-rc2.post1 tag (main head c9bbcf0) to validate the tag on Hygon. The wheel version base follows the tag's own version (0.3.0rc2.post1) rather than the 0.2.1 line every earlier app image carried.

### 2.1.2-0.2.1_g13eb9be.d20260908

*2026-09-08 23:50:00*

vllm 0.24.0 on Hygon DTK 26.04 (CUDA-alias runtime). Carries the flagtree hygon wheel rebuild (FlagTree PR 1020). F/T verified.
