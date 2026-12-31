## Prerequisites

- **Architecture:** x86_64
- **Chip models:** Generic GPU
- **Host driver:** 610.43.02
- **Container toolkit** *(optional)*: nvidia-container-toolkit

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-runtime/flagos-runtime-nvidia-cuda13.0.3:2.3.0`

### Python

3.12

### Application package

`vllm==0.24.0+flagos`


`vllm-plugin-fl==0.3.1`

## Environment

- `VLLM_USE_FLASHINFER_SAMPLER=0`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/vllm0.24.0-generic-13.0.3:2.3.0-0.3.1`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/vllm0.24.0-generic-13.0.3:2.3.0-0.3.1
```

The commands below include the extra `docker run` options this backend recommends for this image.

The two approaches below are alternatives — pick the one that matches how your host runs containers:

### With the container toolkit

Start an interactive shell:

```bash
docker run --rm -it \
  --gpus all \
  --ipc=host \
  --shm-size 64g \
  --ulimit nofile=65535:65535 \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --gpus all \
  --ipc=host \
  --shm-size 64g \
  --ulimit nofile=65535:65535 \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --gpus all \
  --ipc=host \
  --shm-size 64g \
  --ulimit nofile=65535:65535 \
  $IMG vllm-serve --model <path> --port 9000
```

### Without a toolkit — plain docker / podman

Start an interactive shell:

```bash
docker run --rm -it \
  --device /dev/nvidia0 \
  --device /dev/nvidiactl \
  --device /dev/nvidia-uvm \
  -v /usr/bin/nvidia-smi:/usr/bin/nvidia-smi:ro \
  -v /usr/lib/x86_64-linux-gnu/libnvidia-ml.so.1:/usr/lib/x86_64-linux-gnu/libnvidia-ml.so.1:ro \
  -v /usr/lib/x86_64-linux-gnu/libcuda.so.1:/usr/lib/x86_64-linux-gnu/libcuda.so.1:ro \
  --ipc=host \
  --shm-size 64g \
  --ulimit nofile=65535:65535 \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --device /dev/nvidia0 \
  --device /dev/nvidiactl \
  --device /dev/nvidia-uvm \
  -v /usr/bin/nvidia-smi:/usr/bin/nvidia-smi:ro \
  -v /usr/lib/x86_64-linux-gnu/libnvidia-ml.so.1:/usr/lib/x86_64-linux-gnu/libnvidia-ml.so.1:ro \
  -v /usr/lib/x86_64-linux-gnu/libcuda.so.1:/usr/lib/x86_64-linux-gnu/libcuda.so.1:ro \
  --ipc=host \
  --shm-size 64g \
  --ulimit nofile=65535:65535 \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --device /dev/nvidia0 \
  --device /dev/nvidiactl \
  --device /dev/nvidia-uvm \
  -v /usr/bin/nvidia-smi:/usr/bin/nvidia-smi:ro \
  -v /usr/lib/x86_64-linux-gnu/libnvidia-ml.so.1:/usr/lib/x86_64-linux-gnu/libnvidia-ml.so.1:ro \
  -v /usr/lib/x86_64-linux-gnu/libcuda.so.1:/usr/lib/x86_64-linux-gnu/libcuda.so.1:ro \
  --ipc=host \
  --shm-size 64g \
  --ulimit nofile=65535:65535 \
  $IMG vllm-serve --model <path> --port 9000
```

## Changelog

### 2.3.0-0.3.1

*2026-12-31 02:10:35*

- First vllm 0.24.0 app image on this backend with the vllm-plugin-FL 0.3.1 wheel (FlagOS 2.3.0 runtime stack).
