## Prerequisites

- **Architecture:** x86_64
- **Chip models:** Kunlunxin P800
- **Host driver:** 5.37.1
- **Container toolkit** *(optional)*: xpu_container >= 1.0.13

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-base/flagos-base-kunlunxin-xre5.37.1:2.3.0`

### Python

3.10

### Major Python packages

- `apex==0.1`
- `benchflow==1.0.0`
- `colorama==0.4.6`
- `flag_gems==5.4.0`
- `flagcx==0.14.1+xre5.37.1`
- `flagtree==0.7.0+xpu3.6`
- `flash_attn==2.4.2+7e2dd4d`
- `hydrax==0.1.0`
- `hyperparameter==0.5.6`
- `numpy==1.26.4`
- `psutil==6.1.0`
- `regex==2026.4.4`
- `torch==2.9.0+cu129`
- `torch_plugin==0.1.0`
- `torch_xray==2.0.4`
- `torchaudio==2.9.0+cu129`
- `torchvision==0.24.0+cu129`
- `triton==3.6.0+gitcd2d6c1b` *(alternative)*
- `xformers==0.0.29+1e7a8ec.d20260114`
- `xmlir==1.0.0.1+20260605`
- `xtorch_ops==0.1.2935+50a5d6a4`

### Switch compiler

This image includes both FlagTree (default) and Triton. To switch, run `compiler triton` inside the container. Use `compiler flagtree` to switch back, or `compiler` to check the active compiler.

### Choosing a FlagTree version

To use a FlagTree version other than the one above, pass `-e FLAGTREE_VERSION=<version>` to `docker run`, or run `compiler flagtree <version>` in a running container: the wheel is installed into `/opt/flagtree` before the application starts, so no rebuild is needed. Write the full `0.7.0+xpu3.6` form to pin one build.

### Choosing a FlagGems version

Pass `-e FLAGGEMS_VERSION=<version>` to `docker run` to install that FlagGems release before the application starts — no rebuild. `-e FLAGGEMS_VERSION=latest` takes the newest build on the **daily** line instead, which leads the next release; it is the newest on that line, not the newest compared to what the image already carries. The wheel is about 13 MB and is fetched once per container. An in-container install keeps the rest of the stack as built, and a request that cannot be met stops the container rather than starting on a different FlagGems.

## Launch

**With the container toolkit** *(optional)*:

```bash
docker run --rm -it \
  --runtime xpu \
  -e CXPU_VISIBLE_DEVICES=0 \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-kunlunxin-xre5.37.1:2.3.0 bash
```

**Without a toolkit** — plain docker / podman:

```bash
docker run --rm -it \
  --device /dev/xpu0 \
  --device /dev/xpuctrl \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-kunlunxin-xre5.37.1:2.3.0 bash
```

## Verify

Inside the container, confirm the accelerator is visible:

```bash
xpu-smi
```

## Changelog

### 2.3.0rc1

*2026-12-17 07:54:09*

- Held at the 2.2 generation again: python 3.10, `xtorch_ops`
  `0.1.2935+50a5d6a4` and vendor triton `3.6.0+gitcd2d6c1b`.
- The vendor's replacement attention package, `xflashinfer_ops`, exposes
  no `xtorch_ops`-compatible API yet and has no 3.12 build, so the 3.12
  set carries no attention operator at all (flagos-ai/build-infra#2180).
- `proteus` and `xflashinfer_ops` leave the dependency set; `flagcx`
  stays, here at `0.15.0rc1+xre5.37.1`.
- As the candidate image, the flagships come from the candidate index at
  this row's cp310 tag: FlagTree `0.8.0rc1.post20261217+xpu3.6` and
  FlagGems `5.5.0rc1.post20261217`.

*2026-12-16 14:14:26*

- Candidate image: FlagGems `5.5.0rc1.post20261216` and FlagTree
  `0.8.0rc1.post20261215+xpu3.6`, installed from the candidate index.

### 2.3.0

*2026-12-17 07:21:30*

- Held at the 2.2 generation again: python 3.10, `xtorch_ops`
  `0.1.2935+50a5d6a4`, vendor triton `3.6.0+gitcd2d6c1b`, FlagTree
  `0.7.0+xpu3.6`, and no runtime `LD_LIBRARY_PATH` entry of its own.
- The vendor's replacement attention package, `xflashinfer_ops`, exposes
  no `xtorch_ops`-compatible API yet and has no 3.12 build, so the 3.12
  set carries no attention operator at all (flagos-ai/build-infra#2180);
  3.6.0 is also the triton that fixes the two 3.0.0 defects recorded in
  `docs/vendors/kunlunxin.md`.
- `proteus` and `xflashinfer_ops` leave the dependency set; `flagcx`
  stays at `0.14.1+xre5.37.1`.

*2026-12-09 11:13:33*

- Adds `python3-config` to `/flagos/bin`.

*2026-11-29 10:43:55*

Prepends the torch_xmlir directory to this backend's LD_LIBRARY_PATH. torch_xmlir ships its own libbkcl.so, but the SDK's copy of that soname wins on the loader path and lacks bkcl_all_to_all_v_hybrid_params, so importing torch_xmlir fails. Nothing else about the image changes.

*2026-11-29 07:56:44*

Adds proteus 0.1.0 to this backend's runtime dependencies. xmlir's core library links libProteusOps.so, which only that package ships, so importing torch_xmlir fails without it. The vendor delivers it with the same bundle as the rest of the SDK, but nothing declared it.

*2026-11-29 05:52:50*

Moves flagcx to 0.14.1+xre5.37.1, the cp312 build, and off 0.14.0, which is no longer on the index. The wheel is unchanged in kind; the tag is what makes it installable into this row's python 3.12.

*2026-11-29 05:52:50*

Aligns this backend's pins with the vendor's cp312 builds, which the row needs now that it is python 3.12: flagtree 0.7.1+xpu3.6, flash_attn 2.4.2+2b2086c, xformers 0.0.29+f02edb4.d20260401, xmlir 1.0.0.1 and torch_xray 2.0.7, in place of the cp310 builds each replaced. Nothing else about the dependency set changes.

*2026-11-29 05:52:50*

Moves the vendor triton to 3.0.0+f69a5406, the cp312 build shipped in the vendor's xsglang bundle, in place of this line's own 3.6.0+gitcd2d6c1b pick. The 3.6.0 build is not part of what the vendor delivers for this SDK, so the two sides disagreed on the compiler. Whether the two 3.0.0 defects recorded in docs/vendors/kunlunxin.md (the XTDK-LLVM19 SetVector::front() abort and the missing libz3.so.4 at import) persist in this build is not verified here.

*2026-11-29 05:52:50*

Replaces the vendor attention package xtorch_ops 0.1.2935+50a5d6a4 with xflashinfer_ops 0.2.669+463a571c, which is what the vendor's current xsglang bundle ships. The old package is not on the index any more, so a rebuild could not resolve it. Nothing else about the dependency set changes.

*2026-11-10 09:09:44*

Rebuild to ship the current in-image helper script: the `compiler` script's pip installs now honour a pip cache mounted at `PIP_CACHE_DIR` instead of re-downloading the wheel every time (#1709). The FlagTree version request also accepts an explicit `--index-url`, which selects the one index the wheel is fetched from (#1613). The venv PATH prefix is re-asserted after a vendor SDK env script overwrites it (#1486). Nothing else about the image changes.

*2026-10-25 10:02:11*

This image gains the container-start version request: `-e FLAGTREE_VERSION=<ver|latest>` and `-e FLAGGEMS_VERSION=<ver|latest>` override the versions baked in, resolved from the image's own indexes before the application starts. `latest` takes the newest wheel on the daily line. A request that cannot be honoured stops the container with a non-zero exit rather than letting it run on a different version. The image bakes the files those requests read, among them the constraints file that holds an in-container FlagGems install to this image's own pins.

*2026-10-23 03:58:31*

flagcx 0.14.0 becomes a runtime dependency on this backend: configs.yaml deps: now pins flagcx==0.14.0+xre5.37.1, so the DEPS install pulls it from the vendor index and FlagTree resolves libflagcx.so to the package's copy instead of the one triton/_C bundles. Nothing else about the image changes.

*2026-10-17 00:39:20*

This image first carried the FlagTree version override (build-infra #1342, merged 2026-10-14): zz-flagos.sh now honours a FlagTree version requested at container start (`docker run -e FLAGTREE_VERSION=<ver>`), and `compiler flagtree <ver>` does the same in a running container. The requested wheel is installed into /opt/flagtree in place -- fetched from this image's own vendor index (/etc/flagos/vendor-index, written at build time), with the shared lane as a sequential second attempt -- so a FlagTree bump no longer forces a rebuild of this image and of every app image above it. A failed install warns and leaves the baked compiler active. Recorded late: this push is older than the entry above it, and its date is the push that first carried the override.
