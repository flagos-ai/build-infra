## Prerequisites

- **Architecture:** x86_64
- **Chip models:** MThreads MTT S5000
- **Host driver:** 5.2.0-server
- **Container toolkit** *(optional)*: KUAE Cloud Native Toolkits (MT Container Toolkit) >= 2.1.0; driver 5.3.0 needs mtml >= 2.5.0

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-runtime/flagos-runtime-mthreads-musa5.2.0:2.3.0`

### Python

3.10

### Application package

`vllm==0.24.0+flagos`


`vllm-plugin-fl==0.3.0`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/vllm0.24.0-mthreads-musa5.2.0:2.3.0-0.3.0`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/vllm0.24.0-mthreads-musa5.2.0:2.3.0-0.3.0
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

### 2.3.0-0.3.0

*2026-10-26 12:19:36*

- The runtime introduces two container-start flags,
  `-e FLAGTREE_VERSION=<ver|latest>` and `-e FLAGGEMS_VERSION=<ver|latest>`,
  which override the compiler and FlagGems versions baked into the image. A
  request that cannot be honoured stops the container instead of letting it
  run on another version.
- flagcx 0.14.0 is now a runtime dependency, pinned as
  flagcx==0.14.0+musa5.2.0.

### 2.2.0-0.3.0

*2026-09-29 09:55:46*

Rebuild on the mthreads runtime rebuilt with the updated flagtree wheel (same 0.7.0+mthreads3.6 version, new contents, 2026-09-29). Same plugin and app pins as the image it replaces.

*2026-09-28 14:18:59*

The 0.24.0 line moves to the vllm-plugin-FL formal release v0.3.0 (tag = commit f105277). The plugin now ships as the release version (vllm-plugin-fl==0.3.0, one py3-none-any wheel, sha adf5a9e3...451f62, on every vendor index) instead of the v0.3.0-rc2.post2 delivery tag. Same stack and app pins as the rc2.post2 image it replaces; the only delta is the formal release of the same code.

### 2.2.0-0.3.0rc2.post2

*2026-09-20 10:08:31*

This moves the image from 990a8f7 onto the release tag, which carries the MUSA fix that landed with it: PR 537 binds TP workers before the runtime patches, so a TP>1 run no longer places every shard on device 0. Rebuilt on the FlagOS 2.2.0 stack, whose base and runtime carry FlagGems 5.4.0-rc2.post3, and on the vllm-plugin-FL release tag v0.3.0-rc2.post2 (0891073, head of 0.3.0-rc2): the plugin comes from a released tag rather than a pre-merge commit — an immutable pin, and one wheel served by every vendor index.

### 2.1.2-0.3.0rc2.post1_g990a8f7.d20260916

*2026-09-16 14:34:33*

Rebuild on the vllm-plugin-FL 0.3.0-rc2 branch head 990a8f7 — the previous image pinned 5b592be, the pre-merge branch commit of PR 386, which is not the tip of any branch or tag upstream, so no named plugin ref can rebuild it. The image now sits on the release line and carries its dispatch/worker changes as a set: reference fallbacks stay registered when a backend is unavailable (PR 440), FlagGems blacklist entries can be appended per deployment (PR 439), the OOT graph path takes the BreakableCUDAGraphWrapper (PR 342), and the packed-decode GDN beta stays fp32 (PR 385). Rebuilt because PR 386 and FlagGems 5130 — the two upstream dependencies this image was tracking — are merged, so nothing is pending on either.

### 2.1.2-0.3.0rc0_g5b592be.d20260817

*2026-09-01 07:02:18*

vllm 0.24.0 on mthreads musa5.2.0 (PR 386 + FlagGems 5130). F/T verified.
