## Prerequisites

- **Architecture:** x86_64
- **Chip models:** AMD Radeon PRO W7900
- **Host driver:** 6.16.13
- **Container toolkit** *(optional)*: amd-container-toolkit >= 1.3.0

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-runtime/flagos-runtime-amd-rocm7.2.4:2.3.0`

### Python

3.12

### Application package

`vllm==0.24.0+flagos`


`vllm-plugin-fl==0.3.1`

## Environment

- `VLLM_ROCM_USE_SKINNY_GEMM=0`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/vllm0.24.0-amd-rocm7.2.4:2.3.0-0.3.1`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/vllm0.24.0-amd-rocm7.2.4:2.3.0-0.3.1
```

The commands below include the extra `docker run` options this backend recommends for this image.

The two approaches below are alternatives — pick the one that matches how your host runs containers:

### With the container toolkit

Start an interactive shell:

```bash
docker run --rm -it \
  --runtime amd \
  --device /dev/kfd \
  --device /dev/dri \
  --ipc=host \
  --shm-size=16g \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --runtime amd \
  --device /dev/kfd \
  --device /dev/dri \
  --ipc=host \
  --shm-size=16g \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --runtime amd \
  --device /dev/kfd \
  --device /dev/dri \
  --ipc=host \
  --shm-size=16g \
  $IMG vllm-serve --model <path> --port 9000
```

### Without a toolkit — plain docker / podman

Start an interactive shell:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/dri \
  --group-add video \
  --security-opt seccomp=unconfined \
  --ipc=host \
  --shm-size=16g \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/dri \
  --group-add video \
  --security-opt seccomp=unconfined \
  --ipc=host \
  --shm-size=16g \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/dri \
  --group-add video \
  --security-opt seccomp=unconfined \
  --ipc=host \
  --shm-size=16g \
  $IMG vllm-serve --model <path> --port 9000
```

## Changelog

### 2.3.0-0.3.1

*2026-12-31 03:48:21*

- First vllm 0.24.0 app image on this backend with the vllm-plugin-FL 0.3.1 wheel (FlagOS 2.3.0 runtime stack).
- Bake VLLM_ROCM_USE_SKINNY_GEMM=0 into the app layer: vllm 0.24.0 routes every decode / short-prefill GEMM on gfx1x to _rocm_C.wvSplitK, which the repacked +flagos wheel does not ship, so every request failed with HTTP 500 (AttributeError: '_rocm_C' object has no attribute 'wvSplitK'). With the knob off the GEMM falls back to F.linear and serve returns a real completion.
