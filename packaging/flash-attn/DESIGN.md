# flash-attn packaging — design

Status: **implemented.** `README.md` is the operator-facing companion (the
build recipe and upstream facts); this file is the design of record — why, not
what. The live facts are `packaging/flash-attn/Containerfile` and
`.github/workflows/flash-attn-wheel.yml`.

Goal: ship one source-compiled `flash_attn` wheel ABI-locked to an nvidia
runtime image's torch, because Megatron's RL dynamic-batching engine
hard-depends on flash-attn ≥ 2.7.3 and no usable binary wheel exists for the
torch lines our runtime images carry.

## Context

This is the **only self-built nvidia `deps_app` package**. Every other nvidia
dependency installs from a vendor index or PyPI; flash-attn is the exception
because the ABI is the problem, not the availability:

| Property | Choice |
|---|---|
| Product | one `flash_attn` wheel, per backend |
| Wheel shape | backend-specific, ABI-bound to build-time torch |
| Version | upstream public version + a PEP 440 local segment (`+fl.cu130.torch213`) |
| Build env | the nvcr devel image (`nvcc` + cuDNN baked in), no GPU |
| Source | the upstream PyPI sdist (not a git clone) |
| Distribution | `flagos-pypi-nvidia` |

### Decisions taken

| Question | Decision |
|---|---|
| Why self-built | GitHub's newest cu12 wheel (`2.8.3.post1+cu12torch2.8`) is ABI-built against torch 2.8's libtorch and dies at import on torch 2.10/2.13 with `undefined symbol: c10_cuda_check_implementation`. FA3/FA4 have no wheels at all. TE is not needed (`--transformer-impl local` runs the full chain without it — the metax precedent), so flash-attn is the only package that has to build |
| ABI contract | The compiled `.so`'s runtime ABI is bound to the **build-time torch**. The Containerfile pip-installs `TORCH_VERSION` from `TORCH_INDEX`, which must equal the target runtime image's torch exactly. One wheel per backend, distinguished by the PEP 440 local segment (`fl.cu130.torch213` = CUDA 13.0 ABI on torch 2.13) — the same scheme FlagTree and fast-hadamard-transform use |
| Torch source | `flagos-pypi-nvidia` — the same index the runtime image installs torch from, so the build-time torch is byte-identical to the runtime torch. `TORCH_INDEX` is overridable but defaults to it |
| Base image | the nvcr devel image: it already has `nvcc` and cuDNN. Every nvidia backend reuses the same Containerfile; only `BASE_IMAGE`, `TORCH_VERSION` and `WHEEL_TAG` differ |
| Build gates | The image runs its own gates: wheel shape (`flash_attn_2_cuda*.so` present), METADATA version (`2.8.3.post1+<WHEEL_TAG>`), and an import of the installed wheel proving the `.so` links against the pip'd torch. Kernel execution is verified on-node by the Megatron RL E2E, not here |
| Upstream `FORCE_BUILD` | `FLASH_ATTENTION_FORCE_BUILD=TRUE` is required — otherwise the custom `bdist_wheel` (`CachedWheelsCommand`) tries to `urlretrieve` a prebuilt wheel from GitHub releases (the wrong-ABI `cu12torch2.8` artifact) and hangs on the firewalled network |
| Arch control | `FLASH_ATTN_CUDA_ARCHS` (default `80;90;100;120`), not `TORCH_CUDA_ARCH_LIST` — the latter is ignored upstream. H20 → `90` (`sm_90`) |
| Version injection | `FLASH_ATTN_LOCAL_VERSION` env, read by `get_package_version()` → `{public}+{local}`. No sed patch |
| Source form | the aliyun sdist (`pip download --no-binary :all: --no-build-isolation`), not a git clone: the clone path runs `git submodule update --init` for `csrc/cutlass` + `csrc/composable_kernel` against GitHub, while the sdist carries both vendored. `--no-build-isolation` matters because flash-attn has no `pyproject.toml` (isolation would run `setup.py` without torch); metadata prep imports torch, so the download RUN must come after the torch install |
| Extension count | The CUDA build produces exactly one extension, `flash_attn_2_cuda` (imported at runtime as `flash_attn_gpu`). The second `ext_modules.append` in upstream's `setup.py` is the ROCm branch (`IS_ROCM` only) and never fires on CUDA |
| Downgrade ladder | If a compile fails: 2.8.3.post1 → 2.8.3 → 2.8.2 → 2.7.4.post1 (all satisfy the Megatron ≥ 2.7.3 gate) |
| Consumption chain | `configs.yaml` pins the exact wheel with `==` in `deps_app.megatron_rl0.17.1` → `generate_matrix.py` → `megatron-app-image.yml --build-arg APP_DEPS` → `app/megatron/Containerfile.rl` installs it from the vendor PyPI. Build, PyPI upload and app-image install all agree on one artifact |
