## Prerequisites

- **Architecture:** x86_64
- **Chip models:** Hygon BW1000
- **Host driver:** 6.3.30-V1.4.1a
- **Container toolkit** *(optional)*: dcu-container-toolkit >= 1.3.0

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-runtime/flagos-runtime-hygon-dtk26.04:2.3.0`

### Python

3.10

### Application package

`megatron-core[training]==0.18.2`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/megatron_training0.18.2-hygon-dtk26.04:2.3.0-0.4.0`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/megatron_training0.18.2-hygon-dtk26.04:2.3.0-0.4.0
```

The two approaches below are alternatives — pick the one that matches how your host runs containers:

### With the container toolkit

Start an interactive shell:

```bash
docker run --rm -it \
  -e DCU_VISIBLE_DEVICES=all \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  -e DCU_VISIBLE_DEVICES=all \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  -e DCU_VISIBLE_DEVICES=all \
  $IMG megatron-train --model-type GPT
```

### Without a toolkit — plain docker / podman

Start an interactive shell:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/mkfd \
  --device /dev/dri \
  --group-add video \
  -v /opt/hyhal:/opt/hyhal \
  --security-opt seccomp=unconfined \
  $IMG bash
```

Start the app with its default settings:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/mkfd \
  --device /dev/dri \
  --group-add video \
  -v /opt/hyhal:/opt/hyhal \
  --security-opt seccomp=unconfined \
  $IMG
```

Pass arguments to the launcher:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/mkfd \
  --device /dev/dri \
  --group-add video \
  -v /opt/hyhal:/opt/hyhal \
  --security-opt seccomp=unconfined \
  $IMG megatron-train --model-type GPT
```

## Changelog

### 2.3.0-0.4.0

*2026-12-29 15:48:32*

- First build of the megatron_training 0.18.2 app image on the FlagOS 2.3.0 runtime with megatron-core 0.18.2+0.4.0 (MLF v0.4.0).

### 2.2.0-0.3.0

*2026-09-27 12:43:54*

Rebuild on the re-pointed MLF v0.3.0 wheel (128dbd4f3), which now carries MLF #194 (flag_gems paged fallback for CUDA-facing accelerator builds). The 0.18.2 wheel and app images installed the pre-#194 wheel; the fix matters for this image because RL E2E on metax runs the flag_gems paged kernel via the lifted flash-attn gate.

*2026-09-27 09:46:34*

True rebuild on the re-tagged MLF v0.3.0 wheel (213d05856): the first round-2 push re-used the cached pip layer, so the image still carries the pre-#192/#193 wheel. This build runs --no-cache (push=false verify pass first), so the vendor index is resolved fresh and the installed wheel is the post-merge one.

*2026-09-27 08:37:39*

Rebuild on the re-tagged MLF v0.3.0 wheel, which now carries MLF #192 (NullTokenizer bos / local-impl packed-seq guard) and #193 (capability-based paged-attention dispatch for non-NPU platforms). The 0.18.2 app images installed the pre-#192/#193 wheel; the fix matters for this image because RL E2E on the non-NPU backends runs the platform paged kernel.

*2026-09-26 04:51:55*

First megatron-core 0.18.2 app image on the FlagOS 2.2.0 stack. Built from the MLF v0.3.0 tag (full-scope wheel, MLF #189); the install pin states the wheel exactly (0.18.2+0.3.0).
