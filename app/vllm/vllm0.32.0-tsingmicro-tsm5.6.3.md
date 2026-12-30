## Prerequisites

- **Architecture:** x86_64
- **Chip models:** Tsingmicro TX8110
- **Host driver:** 5.6.3.1112
- **Container toolkit** *(optional)*: tx-container-toolkit >= 2.5.0

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-runtime/flagos-runtime-tsingmicro-tsm5.6.3:2.3.0`

### Python

3.12

### Application package

`vllm==0.32.0+flagos`


`vllm-plugin-fl==0.5.0`

## Environment

- `TORCH_DEVICE_BACKEND_AUTOLOAD=0`
- `PRECISION_MODE=2`
- `FL_BACKEND=tsingmicro`
- `GEMS_VENDOR=tsingmicro`
- `VLLM_PLUGINS=fl`
- `VLLM_USE_V2_MODEL_RUNNER=0`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/vllm0.32.0-tsingmicro-tsm5.6.3:2.3.0-0.5.0`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/vllm0.32.0-tsingmicro-tsm5.6.3:2.3.0-0.5.0
```

The commands below include the extra `docker run` options this backend recommends for this image.

The two approaches below are alternatives — pick the one that matches how your host runs containers:

### With the container toolkit

Start an interactive shell:

```bash
docker run --rm -it \
  --runtime=tsingmicro \
  -e TSINGMICRO_VISIBLE_DEVICES=all \
  --init \
  --ipc=host \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --runtime=tsingmicro \
  -e TSINGMICRO_VISIBLE_DEVICES=all \
  --init \
  --ipc=host \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --runtime=tsingmicro \
  -e TSINGMICRO_VISIBLE_DEVICES=all \
  --init \
  --ipc=host \
  $IMG vllm-serve --model <path> --port 9000
```

### Without a toolkit — plain docker / podman

Start an interactive shell:

```bash
docker run --rm -it \
  --privileged \
  --device /dev/accel \
  --device /dev/accel_drv_mgr \
  -v /usr/local/kuiper:/usr/local/kuiper \
  --init \
  --ipc=host \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --privileged \
  --device /dev/accel \
  --device /dev/accel_drv_mgr \
  -v /usr/local/kuiper:/usr/local/kuiper \
  --init \
  --ipc=host \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --privileged \
  --device /dev/accel \
  --device /dev/accel_drv_mgr \
  -v /usr/local/kuiper:/usr/local/kuiper \
  --init \
  --ipc=host \
  $IMG vllm-serve --model <path> --port 9000
```

## Changelog

### 2.3.0-0.5.0

*2026-12-30*

- First vllm 0.32.0 app image on tsingmicro-tsm5.6.3: python 3.12, torch 2.13.0,
  FlagTree `0.8.0+tsingmicro3.7`, FlagGems 5.5.0, FlagCX 0.15.0, flaggems-vllm 0.3.0
  (FlagOS 2.3.0 stack). vllm-plugin-FL 0.5.0 formal release.
