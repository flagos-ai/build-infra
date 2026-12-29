## Prerequisites

- **Architecture:** x86_64
- **Chip models:** MetaX C550
- **Host driver:** 3.9.6
- **Container toolkit** *(optional)*: metax-docker >= 0.15.3

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-runtime/flagos-runtime-metax-maca3.8.1.3:2.3.0`

### Python

3.12

### Application package

`vllm==0.32.0+flagos`


`vllm-plugin-fl==0.5.0`

## Environment

- `GEMS_VENDOR=metax`
- `VLLM_USE_V2_MODEL_RUNNER=1`
- `VLLM_EXECUTE_MODEL_TIMEOUT_SECONDS=1800`
- `VLLM_ALLOW_LONG_MAX_MODEL_LEN=1`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/vllm0.32.0-metax-maca3.8.1.3:2.3.0-0.5.0`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/vllm0.32.0-metax-maca3.8.1.3:2.3.0-0.5.0
```

The commands below include the extra `docker run` options this backend recommends for this image.

The two approaches below are alternatives — pick the one that matches how your host runs containers:

### With the container toolkit

Start an interactive shell:

```bash
metax-docker run --rm -it \
  --ipc=host \
  --shm-size=64g \
  $IMG bash
```

Start the app with its default settings:

```bash
metax-docker run --rm -it \
  --ipc=host \
  --shm-size=64g \
  $IMG
```

Pass arguments to the launcher:

```bash
metax-docker run --rm -it \
  --ipc=host \
  --shm-size=64g \
  $IMG vllm-serve --model <path> --port 9000
```

### Without a toolkit — plain docker / podman

Start an interactive shell:

```bash
docker run --rm -it \
  --device /dev/mxcd \
  --device /dev/dri \
  --group-add video \
  --ipc=host \
  --shm-size=64g \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --device /dev/mxcd \
  --device /dev/dri \
  --group-add video \
  --ipc=host \
  --shm-size=64g \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --device /dev/mxcd \
  --device /dev/dri \
  --group-add video \
  --ipc=host \
  --shm-size=64g \
  $IMG vllm-serve --model <path> --port 9000
```

## Changelog

### 2.3.0-0.5.0

*2026-12-29 11:40:02*

- Bump the vllm-plugin-FL wheel to the 0.5.0 formal release for the vllm 0.32.0 app layer. App image rebuilds on the current 2.3.0 runtime stack.
