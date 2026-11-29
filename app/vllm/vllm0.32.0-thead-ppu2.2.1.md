## Prerequisites

- **Applicable platform:** Aliyun PAI-DSW
- **Architecture:** x86_64
- **Chip models:** T-Head ZW810E
- **Host driver:** 1.3.2

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-runtime/flagos-runtime-thead-ppu2.2.1:2.3.0`

### Python

3.12

### Application package

`vllm==0.32.0+flagos`


`vllm-plugin-fl==0.5.0.dev0+g00a52d1.d20261129`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/vllm0.32.0-thead-ppu2.2.1:2.3.0-0.5.0.dev0_g00a52d1.d20261129`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/vllm0.32.0-thead-ppu2.2.1:2.3.0-0.5.0.dev0_g00a52d1.d20261129
```

### Without a toolkit — plain docker / podman

Start an interactive shell:

```bash
docker run --rm -it \
  --privileged \
  --shm-size=512g \
  --ipc host \
  --network host \
  -v /dev:/dev \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --privileged \
  --shm-size=512g \
  --ipc host \
  --network host \
  -v /dev:/dev \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --privileged \
  --shm-size=512g \
  --ipc host \
  --network host \
  -v /dev:/dev \
  $IMG vllm-serve --model <path> --port 9000
```
