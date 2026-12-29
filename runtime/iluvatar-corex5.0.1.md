## Prerequisites

- **Architecture:** x86_64
- **Chip models:** Iluvatar BI-V150
- **Host driver:** 5.0.1
- **Container toolkit** *(optional)*: ix-container-toolkit >= 1.1.0

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-base/flagos-base-iluvatar-corex5.0.1:2.3.0`

### Python

3.12

### Major Python packages

- `flag_gems==5.4.0`
- `flagcx==0.14.1+corex5.0.1`
- `flagtree==0.7.1a1+iluvatar3.6`
- `numpy==1.26.4`
- `torch==2.13.0+corex.5.0.1`
- `torchaudio==2.11.0+corex.5.0.1`
- `torchvision==0.28.0+corex.5.0.1`
- `triton==3.6.0+corex.5.0.1` *(alternative)*

### Switch compiler

This image includes both FlagTree (default) and Triton. To switch, run `compiler triton` inside the container. Use `compiler flagtree` to switch back, or `compiler` to check the active compiler.

### Choosing a FlagTree version

To use a FlagTree version other than the one above, pass `-e FLAGTREE_VERSION=<version>` to `docker run`, or run `compiler flagtree <version>` in a running container: the wheel is installed into `/opt/flagtree` before the application starts, so no rebuild is needed. Write the full `0.7.1a1+iluvatar3.6` form to pin one build.

### Choosing a FlagGems version

Pass `-e FLAGGEMS_VERSION=<version>` to `docker run` to install that FlagGems release before the application starts — no rebuild. `-e FLAGGEMS_VERSION=latest` takes the newest build on the **daily** line instead, which leads the next release; it is the newest on that line, not the newest compared to what the image already carries. The wheel is about 13 MB and is fetched once per container. An in-container install keeps the rest of the stack as built, and a request that cannot be met stops the container rather than starting on a different FlagGems.

## Launch

**With the container toolkit** *(optional)*:

```bash
docker run --rm -it \
  --runtime iluvatar \
  --env IX_VISIBLE_DEVICES=all \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-iluvatar-corex5.0.1:2.3.0 bash
```

**Without a toolkit** — plain docker / podman:

```bash
docker run --rm -it \
  --device /dev/iluvatar0 \
  --device /dev/itrctl \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-iluvatar-corex5.0.1:2.3.0 bash
```

## Verify

Inside the container, confirm the accelerator is visible:

```bash
ixsmi
```

## Changelog

### 2.3.0rc1

*2026-12-19 08:34:44*

- Candidate image: FlagGems `5.5.0rc1.post20261219` and FlagTree
  `0.8.0rc1.post20261218+iluvatar3.6`, installed from the candidate index.

### 2.3.0

*2026-12-29 07:54:39*

- Rebuilds the runtime image for the FlagOS 2.3.0 stack bump: FlagTree 0.8.0, FlagGems 5.5.0, FlagCX 0.15.0.

*2026-12-09 12:10:16*

- Adds `python3-config` to `/flagos/bin`.

*2026-11-12 14:54:16*

- Installs the newly published `flagcx==0.14.1+corex5.0.1`, so FlagTree
  links the package's `libflagcx.so` instead of the copy `triton/_C`
  bundles. Nothing else about the image changes.

*2026-11-12 14:27:06*

- Rebuilt on the base that now installs `libopenmpi3t64`, so `import torch`
  finds `libmpi.so.40` (through `torch_nvshmem`) and the flagcx wheel can
  be imported in this runtime. Nothing else about the image changes.

*2026-11-12 09:48:29*

- Rebuilt on the base that now carries the CoreX driver userspace
  (libcuda.so.1, libixml.so, ixsmi), so `import torch` works in this
  runtime. Nothing else about the image changes.

*2026-11-12 07:50:26*

- First corex5.0.1 runtime image: the corex5.0.1 base plus the python 3.12
  venv, torch 2.13.0 / torchvision 0.28.0 / torchaudio 2.11.0 / triton
  3.6.0 (all +corex.5.0.1), FlagTree and FlagGems.
