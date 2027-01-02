---
title: FlashAttention
weight: 93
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

flash-attn is the only self-built nvidia `deps_app` package. Megatron's RL
dynamic-batching engine hard-depends on flash-attn ≥ 2.7.3, but the newest
public cu12 wheel is ABI-built against torch 2.8 and dies at import on torch
2.10/2.13, so the wheel is compiled from source and ABI-locked to the target
runtime's torch.

## The ABI contract

The compiled extension binds to the **build-time torch**. The Containerfile
pip-installs torch from the same vendor index the runtime image uses, so the
build-time torch is byte-identical to the runtime torch. The backend is
encoded in the wheel's local segment
(`2.8.3.post1+fl.cu130.torch213` = CUDA 13.0 ABI on torch 2.13), the same
labelling scheme FlagTree and fast-hadamard-transform use.

The source is the upstream PyPI sdist, not a git clone: the sdist vendors
cutlass and composable-kernel, while the clone path fetches submodules from
GitHub. `FLASH_ATTENTION_FORCE_BUILD=TRUE` is mandatory — without it the
custom `bdist_wheel` tries to download the wrong-ABI prebuilt wheel instead
of compiling.

## Full rationale

- [packaging/flash-attn/DESIGN.md](https://github.com/flagos-ai/build-infra/blob/main/packaging/flash-attn/DESIGN.md) — the decisions, in a maintainer-facing form.
- [packaging/flash-attn/README.md](https://github.com/flagos-ai/build-infra/blob/main/packaging/flash-attn/README.md) — the build recipe and upstream facts.
