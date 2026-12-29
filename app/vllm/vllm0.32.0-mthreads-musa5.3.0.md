## Prerequisites

- **Architecture:** x86_64
- **Chip models:** MThreads MTT S5000
- **Host driver:** 5.3.0-server
- **Container toolkit** *(optional)*: KUAE Cloud Native Toolkits (MT Container Toolkit) >= 2.1.0; driver 5.3.0 needs mtml >= 2.5.0

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-runtime/flagos-runtime-mthreads-musa5.3.0:2.3.0`

### Python

3.12

### Application package

`vllm==0.32.0+flagos`


`vllm-plugin-fl==0.5.0`

## Environment

- `VLLM_USE_V2_MODEL_RUNNER=1`
- `VLLM_ALLOW_LONG_MAX_MODEL_LEN=1`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/vllm0.32.0-mthreads-musa5.3.0:2.3.0-0.5.0`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/vllm0.32.0-mthreads-musa5.3.0:2.3.0-0.5.0
```

The commands below include the extra `docker run` options this backend recommends for this image.

The two approaches below are alternatives — pick the one that matches how your host runs containers:

### With the container toolkit

Start an interactive shell:

```bash
docker run --rm -it \
  --runtime mthreads \
  --env MTHREADS_VISIBLE_DEVICES=all \
  --ipc=private \
  --shm-size=64g \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --runtime mthreads \
  --env MTHREADS_VISIBLE_DEVICES=all \
  --ipc=private \
  --shm-size=64g \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --runtime mthreads \
  --env MTHREADS_VISIBLE_DEVICES=all \
  --ipc=private \
  --shm-size=64g \
  $IMG vllm-serve --model <path> --port 9000
```

### Without a toolkit — plain docker / podman

Start an interactive shell:

```bash
docker run --rm -it \
  --device /dev/mtgpu.0 \
  --device /dev/dri \
  -v /usr/bin/mthreads-gmi:/usr/bin/mthreads-gmi:ro \
  --ipc=private \
  --shm-size=64g \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --device /dev/mtgpu.0 \
  --device /dev/dri \
  -v /usr/bin/mthreads-gmi:/usr/bin/mthreads-gmi:ro \
  --ipc=private \
  --shm-size=64g \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --device /dev/mtgpu.0 \
  --device /dev/dri \
  -v /usr/bin/mthreads-gmi:/usr/bin/mthreads-gmi:ro \
  --ipc=private \
  --shm-size=64g \
  $IMG vllm-serve --model <path> --port 9000
```

## Changelog

### 2.3.0-0.5.0

*2026-12-29 10:58:09*

- Bump the vllm-plugin-FL wheel to the 0.5.0 formal release for the vllm 0.32.0 app layer. App image rebuilds on the current 2.3.0 runtime stack.

### 2.3.0-0.5.0rc1_g843ed1d.d20261214

*2026-12-15 05:54:19*

- First vllm 0.32.0 app image on mthreads-musa5.3.0 (FlagOS 2.3.0
  stack: torch 2.13.0.post1+musa20261110, triton-musa 3.6.0, FlagTree
  0.8.0rc1+mthreads3.6, FlagGems 5.4.0).
- Installs the pure-Python plugin wheel
  `0.5.0rc1+g843ed1d.d20261214` (commit 843ed1d, the vllm-plugin-FL
  0.5.0-dev head). MUSA is a PrivateUse1 device, not a CUDA alias, so it
  takes the pure wheel rather than the native `vllm_fl._C` one.
- Adds `flaggems_vllm==0.3.0.dev20261126` as an app-layer dependency: the
  0.5.0-dev plugin's FlagGems provider imports it for its core ops
  (silu/gelu/rotary/moe/attention/mla) and does not declare it.
