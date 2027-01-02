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

amd 的 TransformerEngine wheel 是针对单一目标（RDNA3，`gfx1100`，Radeon PRO
W7900）从源码构建的。公开的 wheel 都不可用：ROCm manylinux 镜像只带 CDNA
fatbin，AMD 按 gfx 族划分的 dev 索引上根本没有 TE，PyPI 上的 TE 条目全是仅
前端的包。

## 为什么构建分两遍

wheel 构建先用 `NVTE_ROCM_ARCH=gfx1100` 编译 TE 本体，再单独编译 **AOTriton
kernel images**：TE 自己的 CMake 硬编码 `AOTRITON_NOIMAGE_MODE=ON`，即使打开
TE 侧的 images 开关也不会产出 kernel images，fused attention 运行期会挂。
Containerfile 的 builder 阶段单独发布一次，后续 TE 升级可复用——runtime 镜像
里有 `hipcc`，但没有编译工具链。

## 运行期边界

在 gfx1100 上必须设置 `NVTE_GEMM_BACKEND=TRITON`（hipBLASLt 对 RDNA3 没有
bias 梯度融合的 wgrad kernel），FP8/MXFP8 不可用且不能放开：硬件本身没有
FP8 矩阵核，放宽 TE 的架构判断只会把断言错误换成错误数值。构建门禁反而
断言这份 wheel 仍报告 FP8 不受支持。

## 完整理由

- [packaging/transformer-engine-amd/DESIGN.md](https://github.com/flagos-ai/build-infra/blob/main/packaging/transformer-engine-amd/DESIGN.md) —— 面向维护者的决策记录。
- [packaging/transformer-engine-amd/Containerfile](https://github.com/flagos-ai/build-infra/blob/main/packaging/transformer-engine-amd/Containerfile) —— 构建理由的注释。
- [docs/vendors/amd.md](https://github.com/flagos-ai/build-infra/blob/main/docs/vendors/amd.md) —— 已验证的运行期事实。
