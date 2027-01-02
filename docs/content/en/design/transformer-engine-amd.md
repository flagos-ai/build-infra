---
title: TransformerEngine (amd)
weight: 94
---

<!--
 Copyright 2026 FlagOS Contributors

 Licensed under the Apache License, Version 2.0 (the "License");
 you may not use this file except in compliance with the License.
 You may obtain a copy of the License at

     http://www.apache.org/licenses/LICENSE-2.0

 Unless required by applicable law or agreed to in writing, software
 distributed under the License is distributed on an "AS IS" BASIS,
 WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 See the License for the specific language governing permissions and
 limitations under the License.
-->

The amd TransformerEngine wheel is source-built for one target: RDNA3
(`gfx1100`, Radeon PRO W7900). No public wheel works — the ROCm manylinux
mirror ships CDNA-only fatbins, AMD's per-gfx dev index has no TE at all, and
PyPI's TE entries are all front-end-only packages.

## Why the build is two passes

The wheel build compiles TE proper with `NVTE_ROCM_ARCH=gfx1100`, then
compiles **AOTriton kernel images separately**: TE's own CMake hardcodes
`AOTRITON_NOIMAGE_MODE=ON`, so enabling the images flag from TE alone still
ships no kernel images and fused attention fails at runtime. The builder stage
of the Containerfile is published once and reused across TE bumps — the
runtime image has `hipcc` but no compiler toolchain.

## Runtime boundaries

On gfx1100, `NVTE_GEMM_BACKEND=TRITON` must be set (hipBLASLt has no
bias-gradient-fused wgrad kernel for RDNA3), and FP8/MXFP8 do not work and
must not be enabled: the hardware has no FP8 matrix core, so relaxing TE's
architecture check would only trade an assertion error for wrong numbers.
The build gate asserts the opposite — that this wheel still reports FP8 as
unsupported.

## Full rationale

- [packaging/transformer-engine-amd/DESIGN.md](https://github.com/flagos-ai/build-infra/blob/main/packaging/transformer-engine-amd/DESIGN.md) — the decisions, in a maintainer-facing form.
- [packaging/transformer-engine-amd/Containerfile](https://github.com/flagos-ai/build-infra/blob/main/packaging/transformer-engine-amd/Containerfile) — the build rationale in comments.
- [docs/vendors/amd.md](https://github.com/flagos-ai/build-infra/blob/main/docs/vendors/amd.md) — the verified runtime facts.
