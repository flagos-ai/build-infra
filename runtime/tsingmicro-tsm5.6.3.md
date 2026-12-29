## Prerequisites

- **Architecture:** x86_64
- **Chip models:** Tsingmicro TX8110
- **Host driver:** 5.6.3.1112
- **Container toolkit** *(optional)*: tx-container-toolkit >= 2.5.0

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-base/flagos-base-tsingmicro-tsm5.6.3:2.3.0`

### Python

3.12

### Major Python packages

- `flag_gems==5.4.0`
- `flagcx==0.14.1+tsm5.6.3`
- `flagtree==0.7.0+tsingmicro3.6`
- `numpy==1.26.4`
- `torch==2.13.0+cpu`
- `torch_txda==0.1.0+20261109.4367a021`
- `torchaudio==2.11.0+cpu`
- `torchvision==0.28.0+cpu`
- `triton==3.7.1` *(alternative)*
- `txops==0.1.0+20261109.e94d9509`

### Switch compiler

This image includes both FlagTree (default) and Triton. To switch, run `compiler triton` inside the container. Use `compiler flagtree` to switch back, or `compiler` to check the active compiler.

### Choosing a FlagTree version

To use a FlagTree version other than the one above, pass `-e FLAGTREE_VERSION=<version>` to `docker run`, or run `compiler flagtree <version>` in a running container: the wheel is installed into `/opt/flagtree` before the application starts, so no rebuild is needed. Write the full `0.7.0+tsingmicro3.6` form to pin one build.

### Choosing a FlagGems version

Pass `-e FLAGGEMS_VERSION=<version>` to `docker run` to install that FlagGems release before the application starts — no rebuild. `-e FLAGGEMS_VERSION=latest` takes the newest build on the **daily** line instead, which leads the next release; it is the newest on that line, not the newest compared to what the image already carries. The wheel is about 13 MB and is fetched once per container. An in-container install keeps the rest of the stack as built, and a request that cannot be met stops the container rather than starting on a different FlagGems.

## Environment

- `USE_TORCH_XLA=0`
- `TORCH_COMPILE_DISABLE=1`
- `PRECISION_MODE=2`

## Launch

**With the container toolkit** *(optional)*:

```bash
docker run --rm -it \
  --runtime=tsingmicro \
  -e TSINGMICRO_VISIBLE_DEVICES=all \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-tsingmicro-tsm5.6.3:2.3.0 bash
```

**Without a toolkit** — plain docker / podman:

```bash
docker run --rm -it \
  --device /dev/accel \
  --device /dev/accel_drv_mgr \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-tsingmicro-tsm5.6.3:2.3.0 bash
```

## Verify

Inside the container, confirm the accelerator is visible:

```bash
tsm_smi
```

## Changelog

### 2.3.0

*2026-12-29 12:46:51*

- Rebuilds the runtime image for the FlagOS 2.3.0 stack bump: FlagTree `0.8.0+tsingmicro3.7`, FlagGems 5.5.0, FlagCX 0.15.0.

*2026-12-09 10:56:29*

- Adds `python3-config` to `/flagos/bin`.

*2026-11-28 04:17:56*

- Rebuilt on the TSM 5.6.3.1112 base: python 3.12 (was 3.10), torch
  2.13.0 (was 2.11.0), flagcx 0.14.1+tsm5.6.3. The backend key moves to
  tsingmicro-tsm5.6.3; the 260610164501 line is not rebuilt.

*2026-11-10 09:29:02*

Rebuild to ship the current in-image helper script: the `compiler` script's pip installs now honour a pip cache mounted at `PIP_CACHE_DIR` instead of re-downloading the wheel every time (#1709). The FlagTree version request also accepts an explicit `--index-url`, which selects the one index the wheel is fetched from (#1613). The venv PATH prefix is re-asserted after a vendor SDK env script overwrites it (#1486). Nothing else about the image changes.

*2026-10-25 10:03:43*

This image gains the container-start version request: `-e FLAGTREE_VERSION=<ver|latest>` and `-e FLAGGEMS_VERSION=<ver|latest>` override the versions baked in, resolved from the image's own indexes before the application starts. `latest` takes the newest wheel on the daily line. A request that cannot be honoured stops the container with a non-zero exit rather than letting it run on a different version. The image bakes the files those requests read, among them the constraints file that holds an in-container FlagGems install to this image's own pins.

*2026-10-23 03:57:52*

flagcx 0.14.0 becomes a runtime dependency on this backend: configs.yaml deps: now pins flagcx==0.14.0+tsm260610, so the DEPS install pulls it from the vendor index and FlagTree resolves libflagcx.so to the package's copy instead of the one triton/_C bundles. Nothing else about the image changes.

*2026-10-17 00:41:35*

This image first carried the FlagTree version override (build-infra #1342, merged 2026-10-14): zz-flagos.sh now honours a FlagTree version requested at container start (`docker run -e FLAGTREE_VERSION=<ver>`), and `compiler flagtree <ver>` does the same in a running container. The requested wheel is installed into /opt/flagtree in place -- fetched from this image's own vendor index (/etc/flagos/vendor-index, written at build time), with the shared lane as a sequential second attempt -- so a FlagTree bump no longer forces a rebuild of this image and of every app image above it. A failed install warns and leaves the baked compiler active. Recorded late: this push is older than the entry above it, and its date is the push that first carried the override.

### 2.3.0rc1

*2026-12-19 08:47:11*

- Candidate image: FlagGems `5.5.0rc1.post20261219` and FlagTree
  `0.8.0rc1.post20261219+tsingmicro3.7`, installed from the candidate index.
