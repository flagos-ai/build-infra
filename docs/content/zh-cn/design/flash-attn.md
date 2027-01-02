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

flash-attn 是唯一自建的 NVIDIA `deps_app` 包。Megatron 的 RL dynamic-batching
引擎硬依赖 flash-attn ≥ 2.7.3，但公开的最新 cu12 wheel 是针对 torch 2.8 的
ABI 构建的，在 torch 2.10/2.13 上 import 即挂，所以这个 wheel 从源码编译，
并 ABI 锁定到目标 runtime 的 torch。

## ABI 契约

编译出的扩展绑定**构建时的 torch**。Containerfile 从 runtime 镜像使用的同一
vendor 索引 pip 安装 torch，保证构建期与运行期的 torch 完全一致。后端信息
编码在 wheel 的 local 段里（`2.8.3.post1+fl.cu130.torch213` = CUDA 13.0 ABI
+ torch 2.13），与 FlagTree、fast-hadamard-transform 用的同一套标签方案。

源码用上游 PyPI sdist，而不是 git clone：sdist 内置了 cutlass 与
composable-kernel，clone 路径则要从 GitHub 拉 submodule。
`FLASH_ATTENTION_FORCE_BUILD=TRUE` 是必需的——否则自定义 `bdist_wheel` 会去
下载 ABI 不匹配的预编译 wheel，而不是真的编译。

## 完整理由

- [packaging/flash-attn/DESIGN.md](https://github.com/flagos-ai/build-infra/blob/main/packaging/flash-attn/DESIGN.md) —— 面向维护者的决策记录。
- [packaging/flash-attn/README.md](https://github.com/flagos-ai/build-infra/blob/main/packaging/flash-attn/README.md) —— 构建说明与上游事实。
