## Prerequisites

- **Architecture:** aarch64
- **Chip models:** Ascend 910B
- **Host driver:** 26.1.1
- **Container toolkit** *(optional)*: Ascend-docker-runtime >= 6.0.RC3

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-base/flagos-base-ascend-cann9.2.1:2.3.0`

### Python

3.12

### Major Python packages

- `attrs==24.2.0`
- `cann-shmem==1.6.0`
- `decorator==5.3.1`
- `flag_gems==5.4.0`
- `flagcx==0.14.1+cann9.2.1`
- `flagtree==0.7.0+ascend3.6`
- `ml-dtypes==0.4.1`
- `numpy==1.26.4`
- `opentelemetry-exporter-otlp-proto-grpc==1.45.2`
- `opentelemetry-exporter-otlp-proto-http==1.45.2`
- `psutil==6.0.0`
- `scipy==1.17.1`
- `torch-npu==2.13.0`
- `torch==2.13.0+cpu`
- `torchaudio==2.11.0+cpu`
- `torchvision==0.28.0+cpu`
- `triton==3.6.0 (+ triton_ascend==3.6.0)` *(alternative)*

### Switch compiler

This image includes both FlagTree (default) and Triton. To switch, run `compiler triton` inside the container. Use `compiler flagtree` to switch back, or `compiler` to check the active compiler.

### Choosing a FlagTree version

To use a FlagTree version other than the one above, pass `-e FLAGTREE_VERSION=<version>` to `docker run`, or run `compiler flagtree <version>` in a running container: the wheel is installed into `/opt/flagtree` before the application starts, so no rebuild is needed. Write the full `0.7.0+ascend3.6` form to pin one build.

### Choosing a FlagGems version

Pass `-e FLAGGEMS_VERSION=<version>` to `docker run` to install that FlagGems release before the application starts — no rebuild. `-e FLAGGEMS_VERSION=latest` takes the newest build on the **daily** line instead, which leads the next release; it is the newest on that line, not the newest compared to what the image already carries. The wheel is about 13 MB and is fetched once per container. An in-container install keeps the rest of the stack as built, and a request that cannot be met stops the container rather than starting on a different FlagGems.

## Launch

**With the container toolkit** *(optional)*:

```bash
docker run --rm -it \
  --privileged \
  --shm-size=1g \
  -e ASCEND_VISIBLE_DEVICES=0,1 \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-ascend-cann9.2.1:2.3.0 bash
```

**Without a toolkit** — plain docker / podman:

```bash
docker run --rm -it \
  --shm-size=1g \
  --device /dev/davinci0 \
  --device /dev/davinci1 \
  --device /dev/davinci_manager \
  --device /dev/devmm_svm \
  --device /dev/hisi_hdc \
  -v /usr/local/Ascend/driver:/usr/local/Ascend/driver \
  -v /usr/local/dcmi:/usr/local/dcmi \
  -v /usr/local/sbin/npu-smi:/usr/local/sbin/npu-smi \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-ascend-cann9.2.1:2.3.0 bash
```

## Verify

Inside the container, confirm the accelerator is visible:

```bash
npu-smi info
```

## Changelog

### 2.3.0rc1

*2026-12-19 08:34:24*

- Candidate image: FlagGems `5.5.0rc1.post20261219` and FlagTree
  `0.8.0rc1.post20261219+ascend3.5`, installed from the candidate index.

### 2.3.0

*2026-12-29 07:56:29*

- Rebuilds the runtime image for the FlagOS 2.3.0 stack bump: FlagTree 0.8.0, FlagGems 5.5.0, FlagCX 0.15.0.

*2026-12-16 09:56:45*

- FlagTree returns to the triton 3.5 ascend line as
  `0.8.0+ascend3.5`, the line this CANN pins. The 3.6 line was a
  workaround for MLIR bytecode that the image's stock `bishengir-opt`
  2.0.0 could not parse for pointer-cast kernels (#1929); upstream
  `6241616c` pins the writer to bytecode v4, so the workaround is no
  longer needed and the image carries the vendor toolchain unmodified.

*2026-12-09 10:42:43*

- Adds `python3-config` to `/flagos/bin`.

*2026-12-06 09:35:47*

- Rebuilt on the current base image, which keeps `vendor.sh` working
  under `set -u`: the `PYTHONPATH` guard reads the variable as
  `${PYTHONPATH:-}`, so a shell started with `-u` no longer aborts with
  `PYTHONPATH: unbound variable` before it runs its own command.

*2026-12-02 05:23:08*

- FlagTree moves to `0.7.0+ascend3.6`, built from FlagTree's triton 3.6
  ascend line. It carries the patched LLVM whose MLIR bytecode this CANN's
  own `bishengir-opt` 2.0.0 parses for kernels that cast an integer to a
  pointer type — vLLM's `_apply_write_kernel` is one — which the 3.5-line
  wheel's output failed (#1929).

*2026-11-20 17:35:44*

- Installs the requirements CANN leaves undeclared on two paths: `tbe`
  imports decorator and ml-dtypes at module load, and ms-service-profiler's
  vllm plugin imports the otlp exporters.

*2026-11-19 15:42:45*

- Rebuilt on the current base image, which no longer lets `vendor.sh`
  overwrite a caller's `PYTHONPATH` (#1882).

*2026-11-10 09:09:56*

Rebuild to ship the current in-image helper script: the `compiler` script's pip installs now honour a pip cache mounted at `PIP_CACHE_DIR` instead of re-downloading the wheel every time (#1709). Nothing else about the image changes.

*2026-11-04 07:42:15*

flagcx 0.14.1+cann9.2.1 becomes a runtime dependency on this backend: configs.yaml deps: now pins flagcx==0.14.1+cann9.2.1, so the DEPS install pulls it from the vendor index and FlagTree resolves libflagcx.so to the package's copy instead of the one triton/_C bundles. Nothing else about the image changes.

*2026-11-04 06:08:40*

- First delivery of this backend's runtime image. It layers the python 3.12
  torch closure — torch 2.13.0+cpu, torch-npu 2.13.0, torchvision 0.28.0
  and torchaudio 2.11.0 — plus numpy 1.26.4 and cann-shmem 1.6.0, with
  FlagGems 5.4.0, on the CANN 9.2.1 base image.
- FlagTree is the default compiler, at 0.7.1a1+ascend3.5 — the published
  ascend build that matches python 3.12. It carries the AscendNPU-IR
  v1.2.x pin rather than one matched to this CANN's bishengir 2.0.0, a
  mismatch measured as no regression across the vllm-critical op set.
- triton 3.6.0 with its triton_ascend 3.6.0 overlay installs beside it in
  /opt/triton as the vendor fallback, switched with `compiler triton`.
