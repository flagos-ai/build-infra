# TransformerEngine (NVIDIA) — PyTorch-binding wheel

Builds the `transformer_engine_torch` binding wheel for the nvidia backends,
ABI-locked to each backend's runtime torch. The workflow is
`.github/workflows/transformer-engine-nvidia-wheel.yml`.

## Why a self-built binding

Upstream publishes three pieces:

| Package | Form | Size |
|---|---|---|
| `transformer_engine` | front-end wheel, `py3-none-any` | 1.3 MB |
| `transformer_engine_cu12` / `_cu13` | prebuilt C++/CUDA core | 682 / 280 MB |
| `transformer_engine_torch` | **sdist only** — no wheel on PyPI | 0.5 MB |

The front-end's `[pytorch]` extra resolves the binding by name, so a backend
needs a binding whose version resolves and whose `.so` links against the
runtime torch. NVIDIA's prebuilt bindings cover torch 2.8.0+cu129 and NGC's
torch only; against our 2.10/2.13 they die on import with
`undefined symbol` — the same defect `packaging/flash-attn/` exists to fix.

## The two wheels

| Backend | build base | torch | local label |
|---|---|---|---|
| `nvidia-cuda12.8` | `cuda:12.8.0-devel` | 2.10.0+cu128 | `cu128torch210` |
| `nvidia-cuda13.0.3` / `nvidia-cuda13.3` | `cuda:13.0.3-devel` | 2.13.0+cu130 | `cu130torch213` |

cu13 is built **once, on the lower minor (13.0.3)**. torch's
`version.cuda` is the only ABI variable and CUDA is forward compatible, so
one wheel serves both 13.0.3 and 13.3. The reverse is not safe.

The local label carries only `(cuda, torch)`: every torch here is an
official wheel (`_GLIBCXX_USE_CXX11_ABI=1`), so the C++ ABI has one value
and a second variant can never exist. If a source-built torch is ever
introduced, restore the ABI segment before shipping.

## Version contract

The binding's version must be `<upstream>+<label>`:
- the public segment stays the upstream version — Megatron gates features on
  `is_te_min_version()`, which ignores a local label, so changing it would
  silently disable features;
- the label is what lets two ABI variants coexist on `flagos-pypi-nvidia`.

NVIDIA's `setup.py` derives both the wheel version **and** the core pin from
one `__version__`, but the cores are published pristine (`2.12.0`) and PEP
440 makes `==2.12.0` exclude local versions. The Containerfile
therefore patches the core pin down to the public segment; its gate refuses
a wheel whose pin carries the label.

## Prerequisites

The mirror must carry, at `TE_VERSION` (2.12.0 — see the Containerfile's
ARG note for why that is a ceiling): `transformer_engine`,
`transformer_engine_cu12`, `transformer_engine_cu13` and the
`transformer_engine_torch` sdist. The vendor index is passed as an extra
index, not the primary one: at 2.12.0 it holds none of the four.

The build container also needs `libcudnn9-dev-cuda-<major>`: the nvcr devel
image ships the cuDNN runtime but **not** `cudnn.h`, and `common.h` includes
it — the compile fails without the dev package.

## Build

```bash
docker build \
  --build-arg RUNTIME_IMAGE=harbor.baai.ac.cn/flagos-runtime/flagos-runtime-nvidia-cuda13.0.3:2.3.0 \
  --build-arg TOOLKIT_IMAGE=nvcr.io/nvidia/cuda:13.0.3-devel-ubuntu24.04 \
  --build-arg TE_CORE=transformer_engine_cu13 \
  --build-arg CUDNN_DEV_PKG=libcudnn9-dev-cuda-13 \
  --build-arg WHEEL_TAG=cu130torch213 \
  -f Containerfile packaging/transformer-engine-nvidia/

cid=$(docker create <image>)
docker cp "$cid:/wheels/." ./wheels/ && docker rm "$cid"
```

The build runs on the runtime image (the toolkit is copied in from the devel
stage) so the `.so` links against exactly the torch the image ships. Its
gates — wheel shape, METADATA version, core pin, metadata-2.2 dynamic
fields — fail `docker build` on a bad wheel, and the smoke step imports the
extension, so a broken wheel never reaches the upload.
