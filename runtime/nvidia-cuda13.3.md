## Prerequisites

- **Architecture:** x86_64
- **Chip models:** NVIDIA H20
- **Host driver:** 610.43.02
- **Container toolkit** *(optional)*: nvidia-container-toolkit

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-base/flagos-base-nvidia-cuda13.3:2.3.0`

### Python

3.12

### Major Python packages

- `flag_gems==5.4.0`
- `flagcx==0.14.1+cuda13.3`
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
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-nvidia-cuda13.3:2.3.0 bash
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
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-nvidia-cuda13.3:2.3.0 bash
```

## Verify

Inside the container, confirm the accelerator is visible:

```bash
nvidia-smi
```

## Changelog

### 2.3.0rc1

*2026-12-19 08:35:56*

- Candidate image: FlagGems `5.5.0rc1.post20261219` and FlagTree
  `0.8.0rc1.post20261219`, installed from the candidate index.

### 2.3.0

*2026-12-29 07:55:22*

- Rebuilds the runtime image for the FlagOS 2.3.0 stack bump: FlagTree 0.8.0, FlagGems 5.5.0, FlagCX 0.15.0.

*2026-12-09 10:47:31*

- Adds `python3-config` to `/flagos/bin`.

*2026-11-10 10:44:29*

Rebuild to ship the current in-image helper script: the `compiler` script's pip installs now honour a pip cache mounted at `PIP_CACHE_DIR` instead of re-downloading the wheel every time (#1709). Nothing else about the image changes.

*2026-11-06 00:29:36*

The flagcx wheel is rebuilt against the torch 2.13 headers and the pin moves to flagcx==0.14.1+cuda13.3: the previous wheel left c10's `materialize_cow_storage` undefined, which broke `import torch` itself. Nothing else about the image changes.

*2026-11-05 13:14:42*

- Moves this backend's torch closure to 2.13: torch 2.13.0+cu130,
  torchvision 0.28.0+cu130, and the triton that torch 2.13 declares —
  triton 3.7.1, replacing 3.6.0 on the fallback path.
- torchaudio stays at 2.11.0+cu130: the cu130 index carries no newer
  torchaudio, and the 2.11.0 wheel declares no requires-dist at all, so
  it is version-independent of the torch above it.
- FlagTree stays at 0.7.0 and bundles its own triton, so the new pin
  moves the T path only; the F path keeps the compiler it had.

*2026-10-25 09:46:58*

This image gains the container-start version request: `-e FLAGTREE_VERSION=<ver|latest>` and `-e FLAGGEMS_VERSION=<ver|latest>` override the versions baked in, resolved from the image's own indexes before the application starts. `latest` takes the newest wheel on the daily line. A request that cannot be honoured stops the container with a non-zero exit rather than letting it run on a different version. The image bakes the files those requests read, among them the constraints file that holds an in-container FlagGems install to this image's own pins.

*2026-10-23 03:45:50*

The flagcx wheel this image carries has been replaced since it was pushed (2026-10-17 00:31 UTC): the wheel build that ran before it failed on exactly these two nvidia rows and was re-dispatched, and the re-upload differs in size from the artifact this build downloaded. Rebuilt with no_cache=true so the DEPS layer re-downloads flagcx==0.14.0+cuda13.3 instead of reusing the cached layer -- an unchanged pin at the same version is exactly what the build cache hides.

*2026-10-17 00:31:29*

This image first carried the FlagTree version override (build-infra #1342, merged 2026-10-14): zz-flagos.sh now honours a FlagTree version requested at container start (`docker run -e FLAGTREE_VERSION=<ver>`), and `compiler flagtree <ver>` does the same in a running container. The requested wheel is installed into /opt/flagtree in place -- fetched from this image's own vendor index (/etc/flagos/vendor-index, written at build time), with the shared lane as a sequential second attempt -- so a FlagTree bump no longer forces a rebuild of this image and of every app image above it. A failed install warns and leaves the baked compiler active. Recorded late: this push is older than the entry above it, and its date is the push that first carried the override.
