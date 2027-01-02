# transformer-engine-amd packaging — design

Status: **implemented.** `Containerfile` carries the full build rationale in
its comments; `docs/vendors/amd.md` records the runtime facts. This file is the
design of record in summary — the *why*, in one place. The live facts are
`packaging/transformer-engine-amd/Containerfile`,
`.github/workflows/transformer-engine-amd-wheel.yml` and
`.github/workflows/transformer-engine-amd-builder.yml`.

Goal: ship a source-compiled TransformerEngine wheel for the RDNA3 target
(`gfx1100`, Radeon PRO W7900), because AMD ships no native TE wheel for RDNA
and every public alternative is unusable on this hardware.

## Context

This is a separate line from `packaging/transformer-engine/`: that one is the
TransformerEngine-FL dispatch layer (pure Python, its own `DESIGN.md`); this
one compiles the ROCm fork itself for one AMD stack.

| Property | Choice |
|---|---|
| Product | one `transformer_engine` wheel for `amd-rocm7.2.4` |
| Wheel shape | backend-specific, gfx1100 kernels |
| Ref | the ROCm fork (`ROCm/TransformerEngine`, default `v2.19_rocm`) |
| Build env | the published builder stage of this same Containerfile, based on the `flagos-runtime-amd-rocm7.2.4` runtime image |
| Build machine | the `self-hosted, amd` runner (the runtime image and `/opt/triton` are cached there); no GPU needed — pure compilation |
| Distribution | `flagos-pypi-amd` |

### Decisions taken

| Question | Decision |
|---|---|
| Why no public wheel works | The ROCm manylinux mirror's `transformer_engine_rocm` is CDNA-only (`.hip_fatbin` carries gfx942/gfx950), so it dies on gfx1100 with `no kernel image is available for execution on the device`. AMD's per-gfx-family dev index (`rocm.frameworks-devreleases.amd.com/whl/`) publishes flash-attn and vllm dev but no TE. PyPI's 32 `transformer_engine` entries are all `py3-none-any` front-end packages with no ROCm binary |
| The build is two passes, both required | 1. TE proper with `NVTE_ROCM_ARCH=gfx1100` — `build_tools/rocm_utils.cmake` defaults to `gfx942 gfx950` but accepts the list verbatim. Two accelerators drop out on their own, neither a failure: HipKittens GEMM (its `KITTENS_SUPPORTED_ARCHS` excludes gfx1100) and CK fused attention (gated off here — its build runs `qola checkout`, which clones ROCm/aiter for a path gfx1100 does not need). 2. **AOTriton kernel images built separately.** Setting `USE_FUSED_ATTN_AOTRITON_BUILD_GPU_KERNELS=ON` does *not* build them: TE's `transformer_engine/common/aotriton/CMakeLists.txt` hardcodes `-DAOTRITON_NOIMAGE_MODE=ON`, so only the C++ shim is built and the download list (`amd-gfx942`/`amd-gfx950`, sha256-pinned) never matches gfx1100. Without images, fused attention fails at runtime with `hipErrorInvalidValue`. AOTriton is therefore configured separately (`AOTRITON_TARGET_ARCH=gfx1100_mod0` — the `_mod0` suffix matters) and its `aotriton.images/amd-gfx11xx/` tree is copied into `transformer_engine/lib/` before the wheel is repacked |
| Why the builder stage is published | The runtime image is a runtime — it has `hipcc` but no gcc/cmake/git/curl. The builder stage installs the toolchain (+ ~90 transitive packages) once and is pushed by `transformer-engine-amd-builder.yml`, so every wheel build starts from it. Same pattern `packaging/flagtree` uses |
| AOTriton reuses the runtime's triton | `AOTRITON_INHERIT_SYSTEM_SITE_TRITON=ON` avoids AOTriton building its own triton from `third_party/triton` (most of an hour in-container). Its venv is created with `--system-site-packages` so the inherited `/opt/triton` is importable. `write_image_signature.py` then calls `importlib.metadata.version("triton")`, and the `/opt/triton` package installs under the name `triton-rocm` — so a `triton` dist-info alias is written first, pointing at the same real tree. That alias is the only fabrication in the Containerfile |
| Build gates | The Containerfile's gates (wheel shape, gfx1100 kernels in the fatbin, AOTriton images present, import smoke) fail `docker build`, so a broken wheel never reaches the upload step |
| Runtime boundaries (verified on W7900, not fixable in the wheel) | `NVTE_GEMM_BACKEND=TRITON` must be set: hipBLASLt has no bias-gradient-fused wgrad kernel for RDNA3, so a `TransformerLayer` backward on the default backend dies in `layernorm_linear.py`'s `wgrad_gemm` with `Unable to find any suitable algorithms`. TE's own Triton GEMM backend clears it (gradcheck rel. err. ~2e-06). FP8/MXFP8 do **not** work and must not be enabled: RDNA3 has no FP8 matrix core — `torch._scaled_mm` refuses gfx1100 and TE's `_compute_fp8_support()` only allows CDNA archs. Changing that architecture check would only turn an assertion error into a runtime error or wrong numbers, so the build gate asserts the opposite: that this TE still reports gfx1100 FP8 as unsupported. Full runtime facts: `docs/vendors/amd.md` |
| Upload | twine from inside the wheel image (wheel and twine live there; the Nexus token travels via env so it lands in no process list or layer), to `flagos-pypi-amd`. A publish leaves one `.wheel-info` line per wheel for the shared `record-wheel-info` job — the catalog row is `transformer_engine`, the same distribution as the NVIDIA line's front end, distinguished by the index and the wheel's backend tag |
