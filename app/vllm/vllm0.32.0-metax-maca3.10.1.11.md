## Prerequisites

- **Architecture:** x86_64
- **Chip models:** MetaX C550
- **Host driver:** 3.100.1
- **Container toolkit** *(optional)*: metax-docker >= 0.15.3

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-runtime/flagos-runtime-metax-maca3.10.1.11:2.3.0`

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

**Published:** `harbor.baai.ac.cn/flagos-app/vllm0.32.0-metax-maca3.10.1.11:2.3.0-0.5.0`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/vllm0.32.0-metax-maca3.10.1.11:2.3.0-0.5.0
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

*2026-12-29 10:51:35*

- Bump the vllm-plugin-FL wheel to the 0.5.0 formal release for the vllm 0.32.0 app layer. App image rebuilds on the current 2.3.0 runtime stack.

### 2.3.0-0.5.0rc1_g843ed1d.d20261214

*2026-12-15 06:45:41*

- First vllm 0.32.0 app image on metax-maca3.10.1.11 (FlagOS 2.3.0
  stack: torch 2.13.0+metax3.10.1.3, triton 3.6.0, FlagTree
  0.7.0+metax3.6, FlagGems 5.4.0).
- Installs the native plugin wheel
  `0.5.0rc1+g843ed1d.d20261214.maca3.10.1.11` (commit 843ed1d, the
  vllm-plugin-FL 0.5.0-dev head): it carries `vllm_fl._C`, whose
  `weak_ref_tensor` gives vLLM's cudagraph capture a real weak reference
  instead of leaking VRAM per graph.
- Adds `flaggems_vllm==0.3.0.dev20261126` as an app-layer dependency: the
  0.5.0-dev plugin's FlagGems provider imports it for its core ops
  (silu/gelu/rotary/moe/attention/mla) and does not declare it.
- Bakes `GEMS_VENDOR=metax` (app env). Without it the plugin cannot tell
  it runs on MetaX — no `is_metax` on PlatformFL, no `mcoplib` in the
  image (kept out on purpose, see configs.yaml) — and its fallback path
  registers no `_C` schemas, so serve dies at
  `torch.ops._C.silu_and_mul`.
