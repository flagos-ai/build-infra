## Prerequisites

- **Architecture:** x86_64
- **Chip models:** Kunlunxin P800
- **Host driver:** 5.37.1
- **Container toolkit** *(optional)*: xpu_container >= 1.0.13

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-runtime/flagos-runtime-kunlunxin-xre5.37.1:2.3.0`

### Python

3.10

### Application package

`vllm==0.32.0+flagos`


`vllm-plugin-fl==0.5.0`

## Environment

- `VLLM_FL_PLATFORM=kunlunxin`
- `VLLM_FL_PREFER=flagos`
- `USE_FLAGGEMS=1`
- `VLLM_FL_FLAGOS_WHITELIST=silu_and_mul,rms_norm,rotary_embedding`
- `VLLM_USE_V2_MODEL_RUNNER=1`
- `VLLM_ALLOW_LONG_MAX_MODEL_LEN=1`
- `VLLM_EXECUTE_MODEL_TIMEOUT_SECONDS=1800`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/vllm0.32.0-kunlunxin-xre5.37.1:2.3.0-0.5.0`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/vllm0.32.0-kunlunxin-xre5.37.1:2.3.0-0.5.0
```

The commands below include the extra `docker run` options this backend recommends for this image.

The two approaches below are alternatives — pick the one that matches how your host runs containers:

### With the container toolkit

Start an interactive shell:

```bash
docker run --rm -it \
  --runtime xpu \
  -e CXPU_VISIBLE_DEVICES=0 \
  --ipc=host \
  --privileged \
  --security-opt seccomp=unconfined \
  --cap-add=SYS_PTRACE \
  --ulimit memlock=-1 \
  --ulimit nofile=120000 \
  --ulimit stack=67108864 \
  --shm-size=128g \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --runtime xpu \
  -e CXPU_VISIBLE_DEVICES=0 \
  --ipc=host \
  --privileged \
  --security-opt seccomp=unconfined \
  --cap-add=SYS_PTRACE \
  --ulimit memlock=-1 \
  --ulimit nofile=120000 \
  --ulimit stack=67108864 \
  --shm-size=128g \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --runtime xpu \
  -e CXPU_VISIBLE_DEVICES=0 \
  --ipc=host \
  --privileged \
  --security-opt seccomp=unconfined \
  --cap-add=SYS_PTRACE \
  --ulimit memlock=-1 \
  --ulimit nofile=120000 \
  --ulimit stack=67108864 \
  --shm-size=128g \
  $IMG vllm-serve --model <path> --port 9000
```

### Without a toolkit — plain docker / podman

Start an interactive shell:

```bash
docker run --rm -it \
  --device /dev/xpu0 \
  --device /dev/xpuctrl \
  --ipc=host \
  --privileged \
  --security-opt seccomp=unconfined \
  --cap-add=SYS_PTRACE \
  --ulimit memlock=-1 \
  --ulimit nofile=120000 \
  --ulimit stack=67108864 \
  --shm-size=128g \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --device /dev/xpu0 \
  --device /dev/xpuctrl \
  --ipc=host \
  --privileged \
  --security-opt seccomp=unconfined \
  --cap-add=SYS_PTRACE \
  --ulimit memlock=-1 \
  --ulimit nofile=120000 \
  --ulimit stack=67108864 \
  --shm-size=128g \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --device /dev/xpu0 \
  --device /dev/xpuctrl \
  --ipc=host \
  --privileged \
  --security-opt seccomp=unconfined \
  --cap-add=SYS_PTRACE \
  --ulimit memlock=-1 \
  --ulimit nofile=120000 \
  --ulimit stack=67108864 \
  --shm-size=128g \
  $IMG vllm-serve --model <path> --port 9000
```

## Changelog

### 2.3.0-0.5.0

*2026-12-29 11:34:10*

- Bump the vllm-plugin-FL wheel to the 0.5.0 formal release for the vllm 0.32.0 app layer. App image rebuilds on the current 2.3.0 runtime stack.
