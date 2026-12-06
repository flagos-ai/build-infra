# TransformerEngine (NVIDIA) — PyTorch-binding wheel

Builds the `transformer_engine_torch` binding wheel for the nvidia backends,
ABI-locked to each backend's runtime torch.
Workflow: `.github/workflows/transformer-engine-nvidia-wheel.yml`.

## Why a self-build

Upstream ships `transformer_engine` (front-end, `py3-none-any`),
`transformer_engine_cu1x` (prebuilt core) and `transformer_engine_torch`
(**sdist only**). NVIDIA's prebuilt bindings cover torch 2.8.0+cu129 and NGC
torch only; against our 2.13 they die on import with `undefined symbol`, the
same defect `packaging/flash-attn/` exists to fix.

## The wheel

| Backend | build base | torch |
|---|---|---|
| `nvidia-cuda13.0.3` / `nvidia-cuda13.3` | `cuda:13.0.3-devel` | 2.13.0+cu130 |

The build runs on the nvcr **devel** image with the backend's exact `torch==`
dep installed from the vendor index — the `packaging/flash-attn/` pattern. The
runtime image would work only if its device plugins were silenced: `flagcx`'s
`_C.so` links `libcuda.so.1`, which exists only on the host driver, and
`docker build` has no device passthrough (issue #2261).

cu13 is built once, on the lower minor: CUDA is forward compatible and torch's
`version.cuda` is the only ABI variable, so one wheel serves 13.0.3 and 13.3.
cu12.8 is frozen in `configs.yaml` and outside the delivery path.

## Version contract

The wheel carries the **upstream version unchanged** (`2.12.0`), no PEP 440
local label:

- a label in METADATA fails the front-end's import-time assert
  `version(transformer_engine_torch) == version(transformer_engine) ==
  version(transformer_engine_cu13)`;
- a label in the filename only is rejected by pip (`MetadataInconsistent`).

So one binding per TE version on the index. A second ABI would need a fused
single-distribution wheel (the hygon/metax shape): no
`transformer_engine_torch` dist exists then, so the assert never runs.

## Prerequisites

The mirror carries `transformer_engine`, `transformer_engine_cu13` and the
sdist at `TE_VERSION`. The build also needs `libcudnn9-dev-cuda-<major>`: the
devel image ships the cuDNN runtime but not `cudnn.h`.

## Build

```bash
docker build \
  --build-arg BASE_IMAGE=nvcr.io/nvidia/cuda:13.0.3-devel-ubuntu24.04 \
  --build-arg TORCH_PIN=torch==2.13.0+cu130 \
  --build-arg TE_CORE=transformer_engine_cu13 \
  -f Containerfile packaging/transformer-engine-nvidia/

cid=$(docker create <image>)
docker cp "$cid:/wheels/." ./wheels/ && docker rm "$cid"
```

The build asserts its interpreter and torch first, gates the wheel's filename,
tag, METADATA version and core pin, then imports the extension — a broken
wheel fails `docker build` and never reaches the upload.
