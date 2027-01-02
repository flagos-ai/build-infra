---
title: FlagOS-Compressor
weight: 92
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

FlagOS-Compressor 是一个纯 Python、约 100 KB 的检查点转换与量化工具。这是
本仓库里最简单的打包线：一个 `py3-none-any` wheel，从上游 release tag 构建，
发布到 hosted 索引。

## 它怎么发布

wheel workflow 只有手动派发。派发时指定上游 ref（通常是 release tag），构建
克隆该 ref，产出版本号就是该 ref `pyproject.toml` 里的静态字符串。没有定时
任务，也没有 per-backend 矩阵——这是 release 产物，不是 daily，一次发布
事件会写入 `packages.yaml`。

## 完整理由

- [packaging/flagos-compressor/DESIGN.md](https://github.com/flagos-ai/build-infra/blob/main/packaging/flagos-compressor/DESIGN.md) —— 面向维护者的决策记录。
- [packaging/flagos-compressor/build.sh](https://github.com/flagos-ai/build-infra/blob/main/packaging/flagos-compressor/build.sh) —— 构建脚本及其 wheel 形状门禁。
