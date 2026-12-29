## Prerequisites

- **Architecture:** x86_64
- **Chip models:** EVAS E200
- **Host driver:** 2.0.4

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-runtime/flagos-runtime-evas-e200-0.2.6.65:2.3.0`

### Python

3.10

### Application package

`vllm==0.32.0+flagos`


`vllm-plugin-fl==0.5.0`

## Environment

- `GEMS_VENDOR=evas`
- `USE_FLAGGEMS=1`
- `ENABLE_DOUBLE_DIE=1`
- `VLLM_USE_V2_MODEL_RUNNER=1`
- `FLAGTREE_AABS=0`
- `TRITON_ALWAYS_COMPILE=0`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/vllm0.32.0-evas-e200-0.2.6.65:2.3.0-0.5.0`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/vllm0.32.0-evas-e200-0.2.6.65:2.3.0-0.5.0
```

The commands below include the extra `docker run` options this backend recommends for this image.

### Without a toolkit — plain docker / podman

Start an interactive shell:

```bash
docker run --rm -it \
  --device /dev/ev0 \
  --device /dev/ev1 \
  --device /dev/ev2 \
  --device /dev/ev3 \
  --device /dev/ev_ctrl \
  --shm-size 16g \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --device /dev/ev0 \
  --device /dev/ev1 \
  --device /dev/ev2 \
  --device /dev/ev3 \
  --device /dev/ev_ctrl \
  --shm-size 16g \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --device /dev/ev0 \
  --device /dev/ev1 \
  --device /dev/ev2 \
  --device /dev/ev3 \
  --device /dev/ev_ctrl \
  --shm-size 16g \
  $IMG vllm-serve --model <path> --port 9000
```
