## Prerequisites

- **Architecture:** x86_64
- **Chip models:** Hygon BW1000
- **Host driver:** 6.3.30-V1.4.1a
- **Container toolkit** *(optional)*: dcu-container-toolkit >= 1.3.0

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-base/flagos-base-hygon-dtk26.04:2.3.0`

### Python

3.10

### Major Python packages

- `apex==1.7.0+dtk2604.torch2100.2609201739.g9783d4`
- `flag_gems==5.4.0`
- `flagcx==0.14.1+dtk2604`
- `flagtree==0.7.1a1+hcu3.6`
- `flash_attn==2.8.3+das185.dtk2604.torch2100.2608132155.g9febea`
- `numpy==1.26.4`
- `torch==2.10.0+das.opt1.dtk2604.2608131652.g28498c`
- `torchaudio==2.10.0+das.opt1.dtk2604.torch2100.2609021532.gdf6f74`
- `torchvision==0.25.0+das185.dtk2604.torch2100.2608130858.gdcd044`
- `triton==3.6.0+das185.dtk2604.torch2100.2608131719.gb796b1` *(alternative)*

### Switch compiler

This image includes both FlagTree (default) and Triton. To switch, run `compiler triton` inside the container. Use `compiler flagtree` to switch back, or `compiler` to check the active compiler.

### Choosing a FlagTree version

To use a FlagTree version other than the one above, pass `-e FLAGTREE_VERSION=<version>` to `docker run`, or run `compiler flagtree <version>` in a running container: the wheel is installed into `/opt/flagtree` before the application starts, so no rebuild is needed. Write the full `0.7.1a1+hcu3.6` form to pin one build.

### Choosing a FlagGems version

Pass `-e FLAGGEMS_VERSION=<version>` to `docker run` to install that FlagGems release before the application starts — no rebuild. `-e FLAGGEMS_VERSION=latest` takes the newest build on the **daily** line instead, which leads the next release; it is the newest on that line, not the newest compared to what the image already carries. The wheel is about 13 MB and is fetched once per container. An in-container install keeps the rest of the stack as built, and a request that cannot be met stops the container rather than starting on a different FlagGems.

## Launch

**With the container toolkit** *(optional)*:

```bash
docker run --rm -it \
  -e DCU_VISIBLE_DEVICES=all \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-hygon-dtk26.04:2.3.0 bash
```

**Without a toolkit** — plain docker / podman:

```bash
docker run --rm -it \
  --device /dev/kfd \
  --device /dev/mkfd \
  --device /dev/dri \
  --group-add video \
  -v /opt/hyhal:/opt/hyhal \
  --security-opt seccomp=unconfined \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-hygon-dtk26.04:2.3.0 bash
```

## Verify

Inside the container, confirm the accelerator is visible:

```bash
hy-smi
```

## Changelog

### 2.3.0rc1

*2026-12-19 08:37:37*

- Candidate image: FlagGems `5.5.0rc1.post20261219` and FlagTree
  `0.8.0rc1.post20261218+hcu3.6`, installed from the candidate index.

### 2.3.0

*2026-12-29 07:56:42*

- Rebuilds the runtime image for the FlagOS 2.3.0 stack bump: FlagTree 0.8.0, FlagGems 5.5.0, FlagCX 0.15.0.

*2026-12-09 10:45:55*

- Adds `python3-config` to `/flagos/bin`.

*2026-12-06 09:39:18*

- Rebuilt on the current base image, which keeps `vendor.sh` working
  under `set -u`: the `PYTHONPATH` guard reads the variable as
  `${PYTHONPATH:-}`, so a shell started with `-u` no longer aborts with
  `PYTHONPATH: unbound variable` before it runs its own command.

*2026-12-01 15:15:29*

- Removes amdsmi from this line's dependencies. torch imports it only
  optionally and catches ModuleNotFoundError, so its absence is survivable.
  The PyPI bindings instead resolve amdsmi_get_gpu_enumeration_info at
  import time, and the 6.3.30 driver this line declares does not export it:
  the import raised AttributeError and `import torch` failed during device
  discovery (#1960). Present-but-mismatched is fatal, absent is not.

*2026-11-25 13:08:10*

apex returns to this line at 1.7.0+dtk2604.torch2100.2609201739.g9783d4:
the index now carries a cp310/torch2100 build, so the reason the deps list
left it out no longer holds. Nothing else about the image changes.

*2026-11-24 15:55:52*

- Moves this line to torch 2.10.0, triton 3.6.0, torchvision 0.25.0,
  torchaudio 2.10.0, flash_attn and transformer_engine on torch2100, and
  flagcx 0.14.1 rebuilt against torch 2.10. apex is gone: no cp310/torch2100
  build exists and MLF's four use sites fall back through try/except.
  FlagTree is 0.7.1a1+hcu3.6, and `compiler()` now points both compilers at
  the base's single aillvm tree, which is the build they both need.
  Verified on a BW1000 node: copy, axpy and fp16 matmul at maxdiff 0.0.

*2026-11-19 15:44:19*

- Rebuilt on the current base image, which no longer lets `vendor.sh`
  overwrite a caller's `PYTHONPATH` (#1882).

*2026-11-19 13:41:54*

- Adds `amdsmi==7.0.2` to this backend's runtime dependencies, so torch's
  cuda monitoring calls work. `hy-smi` exposes no Python API and the
  driver's amdsmi tree at `/opt/hyhal/share/smi` is a host mount the
  image never installs, so the import was missing entirely.

*2026-11-12 01:34:37*

- Adds torchaudio 2.9.0+das.opt1.dtk2604.torch290 to the python 3.10
  closure, so the DTK 26.04 runtime carries the full torch-ecosystem
  triplet (torch/torchvision/torchaudio) that multimodal models need.
- It is the vendor's real cp310 wheel on flagos-pypi-hygon; the pin keeps
  the wheel's build-date+git suffix because the index name carries it.

*2026-11-10 09:26:16*

Rebuild to ship the current in-image helper script: the `compiler` script's pip installs now honour a pip cache mounted at `PIP_CACHE_DIR` instead of re-downloading the wheel every time (#1709). The FlagTree version request also accepts an explicit `--index-url`, which selects the one index the wheel is fetched from (#1613). Nothing else about the image changes.

*2026-10-27 03:24:06*

The base image gains libgoogle-glog0v6t64. The vllm-plugin-FL native build (0.3.0+dtk26.4) links libglog.so.1 — torch's c10 headers pull glog in at compile time — and this vendor's SDK ships no such soname, so the plugin's `vllm_fl._C` failed to import and the app image could not serve. Nothing else about the image changes.

*2026-10-25 09:46:37*

This image gains the container-start version request: `-e FLAGTREE_VERSION=<ver|latest>` and `-e FLAGGEMS_VERSION=<ver|latest>` override the versions baked in, resolved from the image's own indexes before the application starts. `latest` takes the newest wheel on the daily line. A request that cannot be honoured stops the container with a non-zero exit rather than letting it run on a different version. The image bakes the files those requests read, among them the constraints file that holds an in-container FlagGems install to this image's own pins. On the vendor bases whose SDK env assigns PATH absolutely (ascend, hygon), the profile plumbing also re-asserts the venv prefix after that assignment: `pip` was otherwise resolving to the system interpreter, or to none, before the request could run.

*2026-10-23 03:50:32*

flagcx 0.14.0 becomes a runtime dependency on this backend: configs.yaml deps: now pins flagcx==0.14.0+dtk2604, so the DEPS install pulls it from the vendor index and FlagTree resolves libflagcx.so to the package's copy instead of the one triton/_C bundles. Nothing else about the image changes.

*2026-10-17 00:32:31*

This image first carried the FlagTree version override (build-infra #1342, merged 2026-10-14): zz-flagos.sh now honours a FlagTree version requested at container start (`docker run -e FLAGTREE_VERSION=<ver>`), and `compiler flagtree <ver>` does the same in a running container. The requested wheel is installed into /opt/flagtree in place -- fetched from this image's own vendor index (/etc/flagos/vendor-index, written at build time), with the shared lane as a sequential second attempt -- so a FlagTree bump no longer forces a rebuild of this image and of every app image above it. A failed install warns and leaves the baked compiler active. Recorded late: this push is older than the entry above it, and its date is the push that first carried the override.
