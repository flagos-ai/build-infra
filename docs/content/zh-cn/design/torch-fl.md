---
title: torch-fl
weight: 90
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

Torch-FL 每个后端发布一个设备插件 wheel。该 wheel 把 FlagGems 算子暴露成
PyTorch 的自定义设备（`flagos`），并链接各厂商的 libtorch 与 FlagTree——每个
平台有自己的 ABI 与厂商索引，绝不进通用 hosted 索引。

## wheel 怎么构建

构建在 Torch-FL 自己 CI 使用的平台镜像内进行，而不是我们的 runtime 镜像：
我们的后端镜像已升过 torch 2.10，而该构建拒绝 `>=2.10,<2.11` 之外的
torch。每个平台的构建镜像、Python 标签和 runner 都固定在 wheel workflow 的
矩阵里；`image` 派发参数只能覆盖单次运行，且仅限恰好一个平台。

版本号来自 Torch-FL 自己：torch minor 加上平台的 `wheel_local`（例如
`2.10.0+cuda13.3`）。build-infra 这边不手写版本号。如果 wheel 的构建环境
与其平台不匹配——即选错镜像会悄悄产出的错误——上游自己的 preflight 门禁
会让构建直接失败。

## metax 特例

metax 钉住的上游 CI 镜像内建 `FLAGOS_WHEEL_LOCAL=metax3.8.0`，且带 MACA
3.8.0，所以产出 `+metax3.8.0`。MACA 3.8.1.3 后端线改在**该后端自己的
runtime 镜像**里构建（该镜像带 3.8.1.3 SDK 且不设 `FLAGOS_WHEEL_LOCAL`），
并显式传入 vendor torch ABI——因为 hook 里未赋值的间接变量会在 runtime
镜像的环境初始化中报错。

## 完整理由

- [packaging/torch-fl/DESIGN.md](https://github.com/flagos-ai/build-infra/blob/main/packaging/torch-fl/DESIGN.md) —— 面向维护者的决策记录。
- [packaging/torch-fl/README.md](https://github.com/flagos-ai/build-infra/blob/main/packaging/torch-fl/README.md) —— 平台/构建镜像表与运行说明。
