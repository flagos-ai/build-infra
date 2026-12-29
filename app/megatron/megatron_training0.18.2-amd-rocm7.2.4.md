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

`megatron-core[training]==0.18.2`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/megatron_training0.18.2-amd-rocm7.2.4:2.3.0-0.4.0`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/megatron_training0.18.2-amd-rocm7.2.4:2.3.0-0.4.0
```

The two approaches below are alternatives — pick the one that matches how your host runs containers:

### With the container toolkit

Start an interactive shell:

```bash
docker run --rm -it \
  --runtime amd \
  --device /dev/kfd \
  --device /dev/dri \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --runtime amd \
  --device /dev/kfd \
  --device /dev/dri \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --runtime amd \
  --device /dev/kfd \
  --device /dev/dri \
  $IMG megatron-train --model-type GPT
```

### Without a toolkit — plain docker / podman

Start an interactive shell:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/dri \
  --group-add video \
  --security-opt seccomp=unconfined \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/dri \
  --group-add video \
  --security-opt seccomp=unconfined \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/dri \
  --group-add video \
  --security-opt seccomp=unconfined \
  $IMG megatron-train --model-type GPT
```

## Changelog

### 2.3.0-0.4.0

*2026-12-29 16:05:38*

- First build of the megatron_training 0.18.2 app image on the FlagOS 2.3.0 runtime with megatron-core 0.18.2+0.4.0 (MLF v0.4.0).
