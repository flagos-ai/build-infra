## Prerequisites

- **Architecture:** x86_64
- **Chip models:** Iluvatar BI-V150
- **Host driver:** 5.0.1
- **Container toolkit** *(optional)*: ix-container-toolkit >= 1.1.0

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-runtime/flagos-runtime-iluvatar-corex5.0.1:2.3.0`

### Python

3.12

### Application package

`vllm==0.24.0+flagos`


`vllm-plugin-fl==0.3.1`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/vllm0.24.0-iluvatar-corex5.0.1:2.3.0-0.3.1`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/vllm0.24.0-iluvatar-corex5.0.1:2.3.0-0.3.1
```

The commands below include the extra `docker run` options this backend recommends for this image.

The two approaches below are alternatives — pick the one that matches how your host runs containers:

### With the container toolkit

Start an interactive shell:

```bash
docker run --rm -it \
  --runtime iluvatar \
  --env IX_VISIBLE_DEVICES=all \
  --ipc=host \
  --shm-size=64g \
  --ulimit nofile=65535:65535 \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --runtime iluvatar \
  --env IX_VISIBLE_DEVICES=all \
  --ipc=host \
  --shm-size=64g \
  --ulimit nofile=65535:65535 \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --runtime iluvatar \
  --env IX_VISIBLE_DEVICES=all \
  --ipc=host \
  --shm-size=64g \
  --ulimit nofile=65535:65535 \
  $IMG vllm-serve --model <path> --port 9000
```

### Without a toolkit — plain docker / podman

Start an interactive shell:

```bash
docker run --rm -it \
  --device /dev/iluvatar0 \
  --device /dev/itrctl \
  --ipc=host \
  --shm-size=64g \
  --ulimit nofile=65535:65535 \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --device /dev/iluvatar0 \
  --device /dev/itrctl \
  --ipc=host \
  --shm-size=64g \
  --ulimit nofile=65535:65535 \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --device /dev/iluvatar0 \
  --device /dev/itrctl \
  --ipc=host \
  --shm-size=64g \
  --ulimit nofile=65535:65535 \
  $IMG vllm-serve --model <path> --port 9000
```

## Changelog

### 2.3.0-0.3.1

*2026-12-30 11:06:29*

- First vllm 0.24.0 app image on this backend with the vllm-plugin-FL 0.3.1 wheel (FlagOS 2.3.0 runtime stack).
