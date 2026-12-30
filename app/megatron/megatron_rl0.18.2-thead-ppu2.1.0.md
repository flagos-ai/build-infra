## Prerequisites

- **Applicable platform:** Aliyun PAI-DSW
- **Architecture:** x86_64
- **Chip models:** T-Head ZW810E
- **Host driver:** 2.0.0

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-runtime/flagos-runtime-thead-ppu2.1.0:2.3.0`

### Python

3.12

### Application package

`megatron-core[rl]==0.18.2`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/megatron_rl0.18.2-thead-ppu2.1.0:2.3.0-0.4.0`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/megatron_rl0.18.2-thead-ppu2.1.0:2.3.0-0.4.0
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

**No launcher yet.** This image doesn't ship a launcher or a default command yet — start an interactive shell to inspect it. The launcher will be added together with the app's entry point.

## Changelog

### 2.3.0-0.4.0

*2026-12-30 04:00:20*

- First build of the megatron_rl 0.18.2 app image on the FlagOS 2.3.0 runtime with megatron-core 0.18.2+0.4.0 (MLF v0.4.0).
