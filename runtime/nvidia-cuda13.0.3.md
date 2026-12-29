## Prerequisites

- **Architecture:** x86_64
- **Chip models:** NVIDIA H20
- **Host driver:** 610.43.02
- **Container toolkit** *(optional)*: nvidia-container-toolkit

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-base/flagos-base-nvidia-cuda13.0.3:2.3.0`

### Python

3.12

### Major Python packages

- `flag_gems==5.4.0`
- `flagcx==0.14.1+cuda13.0.3`
- `flagtree==0.7.0`
- `numpy==1.26.4`
- `torch==2.13.0+cu130`
- `torchaudio==2.11.0+cu130`
- `torchvision==0.28.0+cu130`
- `triton==3.7.1` *(alternative)*

### Switch compiler

This image includes both FlagTree (default) and Triton. To switch, run `compiler triton` inside the container. Use `compiler flagtree` to switch back, or `compiler` to check the active compiler.

### Choosing a FlagTree version

To use a FlagTree version other than the one above, pass `-e FLAGTREE_VERSION=<version>` to `docker run`, or run `compiler flagtree <version>` in a running container: the wheel is installed into `/opt/flagtree` before the application starts, so no rebuild is needed. Write the full `0.7.0` form to pin one build.

### Choosing a FlagGems version

Pass `-e FLAGGEMS_VERSION=<version>` to `docker run` to install that FlagGems release before the application starts — no rebuild. `-e FLAGGEMS_VERSION=latest` takes the newest build on the **daily** line instead, which leads the next release; it is the newest on that line, not the newest compared to what the image already carries. The wheel is about 13 MB and is fetched once per container. An in-container install keeps the rest of the stack as built, and a request that cannot be met stops the container rather than starting on a different FlagGems.

## Environment

- `USE_FLAGTUNE_COST_MODEL=0`

## Launch

**With the container toolkit** *(optional)*:

```bash
docker run --rm -it \
  --gpus all \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-nvidia-cuda13.0.3:2.3.0 bash
```

**Without a toolkit** — plain docker / podman:

```bash
docker run --rm -it \
  --device /dev/nvidia0 \
  --device /dev/nvidiactl \
  --device /dev/nvidia-uvm \
  -v /usr/bin/nvidia-smi:/usr/bin/nvidia-smi:ro \
  -v /usr/lib/x86_64-linux-gnu/libnvidia-ml.so.1:/usr/lib/x86_64-linux-gnu/libnvidia-ml.so.1:ro \
  -v /usr/lib/x86_64-linux-gnu/libcuda.so.1:/usr/lib/x86_64-linux-gnu/libcuda.so.1:ro \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-nvidia-cuda13.0.3:2.3.0 bash
```

## Verify

Inside the container, confirm the accelerator is visible:

```bash
nvidia-smi
```

## Changelog

### 2.3.0

*2026-12-29 07:45:57*

- Rebuilds the runtime image for the FlagOS 2.3.0 stack bump: FlagTree 0.8.0, FlagGems 5.5.0, FlagCX 0.15.0.

*2026-12-09 10:41:07*

- Adds `python3-config` to `/flagos/bin`.

*2026-11-25 12:47:45*

flagcx moves to this line's own build, 0.14.1+cuda13.0.3: it is compiled in this row's builder against the 2204 NCCL suite this CUDA minor ships, where the 13.3 wheel had been borrowed. Nothing else about the image changes.

*2026-11-25 11:54:52*

First delivery for this backend: the same torch 2.13 closure the cuda13.3 line carries (torch 2.13.0+cu130, torchvision 0.28.0+cu130, torchaudio 2.11.0+cu130, triton 3.7.1 on the T path) on a CUDA 13.0.3 base, so the toolkit minor matches the wheels' compile target. flagcx stays at 0.14.1+cuda13.3 — it is the wheel carrying a libflagcx.so linked against libcudart.so.13.

### 2.3.0rc1

*2026-12-19 08:30:11*

- Candidate image: FlagGems `5.5.0rc1.post20261219` and FlagTree
  `0.8.0rc1.post20261219`, installed from the candidate index.
