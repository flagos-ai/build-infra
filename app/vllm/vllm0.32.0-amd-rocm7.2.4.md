## Prerequisites

- **Architecture:** x86_64
- **Chip models:** AMD Radeon PRO W7900
- **Host driver:** 6.16.13
- **Container toolkit** *(optional)*: amd-container-toolkit >= 1.3.0

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-runtime/flagos-runtime-amd-rocm7.2.4:2.3.0`

### Python

3.12

### Application package

`vllm==0.32.0+flagos`


`vllm-plugin-fl==0.5.0`

## Environment

- `USE_FLAGGEMS=1`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/vllm0.32.0-amd-rocm7.2.4:2.3.0-0.5.0`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/vllm0.32.0-amd-rocm7.2.4:2.3.0-0.5.0
```

The commands below include the extra `docker run` options this backend recommends for this image.

The two approaches below are alternatives — pick the one that matches how your host runs containers:

### With the container toolkit

Start an interactive shell:

```bash
docker run --rm -it \
  --runtime amd \
  --device /dev/kfd \
  --device /dev/dri \
  --ipc=host \
  --shm-size=16g \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --runtime amd \
  --device /dev/kfd \
  --device /dev/dri \
  --ipc=host \
  --shm-size=16g \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --runtime amd \
  --device /dev/kfd \
  --device /dev/dri \
  --ipc=host \
  --shm-size=16g \
  $IMG vllm-serve --model <path> --port 9000
```

### Without a toolkit — plain docker / podman

Start an interactive shell:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/dri \
  --group-add video \
  --security-opt seccomp=unconfined \
  --ipc=host \
  --shm-size=16g \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/dri \
  --group-add video \
  --security-opt seccomp=unconfined \
  --ipc=host \
  --shm-size=16g \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/dri \
  --group-add video \
  --security-opt seccomp=unconfined \
  --ipc=host \
  --shm-size=16g \
  $IMG vllm-serve --model <path> --port 9000
```

## Changelog

### 2.3.0-0.5.0

*2026-12-29 10:48:42*

- Bump the vllm-plugin-FL wheel to the 0.5.0 formal release for the vllm 0.32.0 app layer. App image rebuilds on the current 2.3.0 runtime stack.

### 2.3.0rc1-0.5.0rc1

*2026-12-15 11:37:01*

- Candidate image of the 2.3.0 line on amd-rocm7.2.4: runtime `2.3.0rc1`
  (FlagGems 5.5.0rc1, FlagTree 0.8.0rc1+amd3.6) with plugin `0.5.0rc1`
  and `flaggems_vllm==0.3.0rc1`, all from the candidate index.

### 2.3.0-0.5.0.dev0_g814b6d3.d20261117

*2026-11-17 11:47:58*

- First vllm 0.32.0 app image on amd-rocm7.2.4, FlagGems 5.4.0, FlagTree 0.7.0+amd3.6 (FlagOS 2.3.0 stack).
- Installs the pure-Python plugin wheel `0.5.0.dev0+g814b6d3.d20261117` (commit 814b6d3 on the vllm-plugin-FL 0.5.0-dev branch).
- Adds `flaggems_vllm==0.3.0.dev20261117` as an app-layer dependency:
  the 0.5.0-dev plugin's FlagGems backend imports it for its core ops
  (silu/gelu/rotary/moe/attention/mla) and does not declare it.
