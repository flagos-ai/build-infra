## Prerequisites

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


`vllm-plugin-fl==0.5.0`

## Environment

- `VLLM_USE_V2_MODEL_RUNNER=1`
- `USE_FLAGTUNE=0`
- `VLLM_ENGINE_ITERATION_TIMEOUT_S=72000`
- `VLLM_RPC_TIMEOUT=72000000`
- `VLLM_EXECUTE_MODEL_TIMEOUT_SECONDS=7200`

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/vllm0.32.0-thead-ppu2.2.1:2.3.0-0.5.0`

The image name is long — assign it to a variable first:

```bash
IMG=harbor.baai.ac.cn/flagos-app/vllm0.32.0-thead-ppu2.2.1:2.3.0-0.5.0
```

The commands below include the extra `docker run` options this backend recommends for this image.

### Without a toolkit — plain docker / podman

Start an interactive shell:

```bash
docker run --rm -it \
  --privileged \
  --shm-size=512g \
  --ipc host \
  --network host \
  -v /dev:/dev \
  --ulimit memlock=-1 \
  --ulimit stack=67108864 \
  --init \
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
  --ulimit memlock=-1 \
  --ulimit stack=67108864 \
  --init \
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
  --ulimit memlock=-1 \
  --ulimit stack=67108864 \
  --init \
  $IMG vllm-serve --model <path> --port 9000
```

## Changelog

### 2.3.0-0.5.0

*2026-12-29 11:16:37*

- Bump the vllm-plugin-FL wheel to the 0.5.0 formal release for the vllm 0.32.0 app layer. App image rebuilds on the current 2.3.0 runtime stack.

### 2.3.0-0.5.0.dev0_g00a52d1.d20261129

*2026-11-30 10:11:52*

- Rebuilt on the runtime that now carries flagcx 0.14.1+ppu2.2.1.

*2026-11-30 06:25:45*

- Rebuilt on the runtime that carries FlagTree 0.7.1+ppu3.6. The vllm and
  plugin pins are unchanged.

*2026-11-29 07:45:50*

- First delivery on the PPU SDK 2.2.1 line: torch 2.13.0 (was 2.10.0),
  which is also what lets torchvision and torchaudio install — their
  multimodal path is why this image carries them.
- flash_attn_3 is the vendor's prebuilt wheel for this environment —
  3.0.0, whose local tag names torch 2.13 / CUDA 13.0, so a torch bump
  needs a new wheel. It is published under the version its own metadata
  declares; the vendor's copy shipped under a build-tag filename, which
  pip rejects as an inconsistent version.
- The plugin is `0.5.0.dev0`, built from the release tag rather than the
  0.5.0-dev branch head the 2.1.0 image used, so the version is
  reproducible instead of carrying a commit and date.
