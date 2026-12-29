## Prerequisites

- **Architecture:** x86_64
- **Chip models:** MThreads MTT S5000
- **Host driver:** 5.3.0-server
- **Container toolkit** *(optional)*: KUAE Cloud Native Toolkits (MT Container Toolkit) >= 2.1.0; driver 5.3.0 needs mtml >= 2.5.0

## Image contents

### Built on

`harbor.baai.ac.cn/flagos-base/flagos-base-mthreads-musa5.3.0:2.3.0`

### Python

3.12

### Major Python packages

- `flag_gems==5.4.0`
- `flagcx==0.14.1+musa5.3.0`
- `flagtree==0.7.0+mthreads3.6`
- `mkl==2024.0.0`
- `numpy==1.26.4`
- `torch==2.13.0.post1+musa20261110`
- `torch_musa==2.13.0.post1+musa20261110`
- `torchada==0.1.117`
- `torchaudio==2.11.0.post2+musa20261110`
- `torchvision==0.28.0.post1+musa5.3.0`
- `triton-musa==3.6.0+musa5.3.0` *(alternative)*

### Switch compiler

This image includes both FlagTree (default) and Triton. To switch, run `compiler triton` inside the container. Use `compiler flagtree` to switch back, or `compiler` to check the active compiler.

### Choosing a FlagTree version

To use a FlagTree version other than the one above, pass `-e FLAGTREE_VERSION=<version>` to `docker run`, or run `compiler flagtree <version>` in a running container: the wheel is installed into `/opt/flagtree` before the application starts, so no rebuild is needed. Write the full `0.7.0+mthreads3.6` form to pin one build.

### Choosing a FlagGems version

Pass `-e FLAGGEMS_VERSION=<version>` to `docker run` to install that FlagGems release before the application starts — no rebuild. `-e FLAGGEMS_VERSION=latest` takes the newest build on the **daily** line instead, which leads the next release; it is the newest on that line, not the newest compared to what the image already carries. The wheel is about 13 MB and is fetched once per container. An in-container install keeps the rest of the stack as built, and a request that cannot be met stops the container rather than starting on a different FlagGems.

## Launch

**With the container toolkit** *(optional)*:

```bash
docker run --rm -it \
  --runtime mthreads \
  --env MTHREADS_VISIBLE_DEVICES=all \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-mthreads-musa5.3.0:2.3.0 bash
```

**Without a toolkit** — plain docker / podman:

```bash
docker run --rm -it \
  --device /dev/mtgpu.0 \
  --device /dev/dri \
  -v /usr/bin/mthreads-gmi:/usr/bin/mthreads-gmi:ro \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-mthreads-musa5.3.0:2.3.0 bash
```

## Verify

Inside the container, confirm the accelerator is visible:

```bash
mthreads-gmi
```

## Changelog

### 2.3.0rc1

*2026-12-19 08:33:44*

- Candidate image: FlagGems `5.5.0rc1.post20261219` and FlagTree
  `0.8.0rc1.post20261219+mthreads3.6`, installed from the candidate index.

### 2.3.0

*2026-12-29 07:53:23*

- Rebuilds the runtime image for the FlagOS 2.3.0 stack bump: FlagTree 0.8.0, FlagGems 5.5.0, FlagCX 0.15.0.

*2026-12-15 05:46:25*

- FlagTree moves from `0.7.0+mthreads3.6` to `0.8.0rc1+mthreads3.6`.
  It is the default compiler; triton-musa 3.6.0 stays the fallback,
  unchanged.
- The cp312 wheel of the 0.7.0 version cannot compile `tl.dot` on this
  line: its LLVM rejects `llvm.musa.sqmma.desc.half`'s operand type, so
  every matmul in the F path fails to translate to LLVM IR. The 0.8.0rc1
  wheel compiles the same kernels and serves vLLM 0.32.0 to completion.

*2026-12-09 10:49:44*

- Adds `python3-config` to `/flagos/bin`.

*2026-12-07 04:57:59*

- Adds `torchada==0.1.117`.

*2026-11-15 10:01:14*

- First mthreads 5.3.0 runtime image: the MUSA 5.3.0 base plus the python
  3.12 venv, torch 2.13.0.post1+musa20261110, torch_musa, torchaudio
  2.11.0.post2, torchvision 0.28.0.post1+musa5.3.0, mkl 2024.0.0 and
  numpy 1.26.4, with FlagGems 5.4.0.
- FlagTree `0.7.0+mthreads3.6` joins the vendor triton, as the default
  compiler.
- `flagcx 0.14.1+musa5.3.0` is pinned in deps:, so FlagTree resolves
  libflagcx.so to the package's copy rather than the one triton/_C
  bundles.
