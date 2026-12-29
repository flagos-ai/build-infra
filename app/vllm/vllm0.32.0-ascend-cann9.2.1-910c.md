## Prerequisites

- **Architecture:** aarch64
- **Chip models:** Ascend 910C
- **Host driver:** 26.1.1
- **Container toolkit** *(optional)*: Ascend-docker-runtime >= 6.0.RC3

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-runtime/flagos-runtime-ascend-cann9.2.1-910c:2.3.0`

### Python

3.12

### Application package

`vllm==0.32.0+flagos`


`vllm-plugin-fl==0.5.0`

## Environment

- `FLAGGEMS_ASCEND_TENSORVIEW=0`
- `VLLM_USE_V2_MODEL_RUNNER=1`
- `VLLM_EXECUTE_MODEL_TIMEOUT_SECONDS=1800`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/vllm0.32.0-ascend-cann9.2.1-910c:2.3.0-0.5.0`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/vllm0.32.0-ascend-cann9.2.1-910c:2.3.0-0.5.0
```

The commands below include the extra `docker run` options this backend recommends for this image.

The two approaches below are alternatives — pick the one that matches how your host runs containers:

### With the container toolkit

Start an interactive shell:

```bash
docker run --rm -it \
  --privileged \
  --shm-size=1g \
  -e ASCEND_VISIBLE_DEVICES=0,1 \
  --ipc=host \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --privileged \
  --shm-size=1g \
  -e ASCEND_VISIBLE_DEVICES=0,1 \
  --ipc=host \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --privileged \
  --shm-size=1g \
  -e ASCEND_VISIBLE_DEVICES=0,1 \
  --ipc=host \
  $IMG vllm-serve --model <path> --port 9000
```

### Without a toolkit — plain docker / podman

Start an interactive shell:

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
  --ipc=host \
  $IMG bash
```

Start the app with its default settings:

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
  --ipc=host \
  $IMG
```

Pass arguments to the launcher:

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
  --ipc=host \
  $IMG vllm-serve --model <path> --port 9000
```

## Changelog

### 2.3.0-0.5.0

*2026-12-29 10:51:29*

- Bump the vllm-plugin-FL wheel to the 0.5.0 formal release for the vllm 0.32.0 app layer. App image rebuilds on the current 2.3.0 runtime stack.
