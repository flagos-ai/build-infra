---
title: FlagGems-vllm
weight: 91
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

FlagGems-vllm 是 vllm-plugin-FL 的纯 Python 算子伴侣。与 FlagGems 一样，它
是一个不带容器的 `py3-none-any` wheel，但版本规则不同：上游没有 scm 版本，
只有 `pyproject.toml` 里的静态字符串。

## 三条线

- **daily**：从 `main` 构建，静态基线加 UTC 日期（`0.3.0.dev20261104`），
  发布到 `flagos-pypi-daily`。
- **RC**：显式指定版本（`0.3.0rc1.post20261216`），发布到候选线。
- **release tag**：直接用 tag 本身，由 `flaglibs` 行构建并发布到
  `flagos-pypi-hosted`。

带日期的 daily 排在声明的 dev 版本之上、它之前的 release 之下；RC 戳排在
它跟随的 RC 之上、下一个 RC 之下。如果手动派发给了 tag 而静态字符串与之
不一致，构建会打 WARNING 并以 tag 为准。

## 门禁

wheel 必须是 `py3-none-any`，且版本号必须精确等于计算结果；`src/` 下的每个
`*.yaml` 必须都在 wheel 里——这些是 per-backend tune 配置，丢了之后 wheel
仍能 import，但节点上找不到任何配置。daily 线不写入 `packages.yaml`，理由
与 FlagGems daily 相同：catalog 会一天多一行。

## 完整理由

- [packaging/flaggems-vllm/DESIGN.md](https://github.com/flagos-ai/build-infra/blob/main/packaging/flaggems-vllm/DESIGN.md) —— 面向维护者的决策记录。
- [packaging/flaggems-vllm/README.md](https://github.com/flagos-ai/build-infra/blob/main/packaging/flaggems-vllm/README.md) —— 版本规则与构建说明。
