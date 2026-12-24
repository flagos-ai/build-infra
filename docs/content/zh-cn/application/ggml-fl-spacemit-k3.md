---
title: "ggml-fl · 进迭时空 K3（原生部署）"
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

在进迭时空 K3 上直接编译并运行 llama.cpp，用 ggml-fl 将模型计算卸载到 K3 的 AI 核。以下示例使用 Qwen3-4B Q4_0，直接在 Linux 主机执行，无需容器。

本页对应 FlagOS 2.3 的 [ggml-fl v0.1.0rc](https://github.com/flagos-ai/ggml-fl/tree/v0.1.0rc)。该版本的仓库名为 ggml-fl，构建目标仍为 `ggml-flagos`，动态库为 `libggml-flagos.so`。

## 前置条件

- 硬件与系统 — SpacemiT K3, Linux `riscv64`
- 工具链 — Bash, Git, curl, CMake ≥ 3.18, Ninja, 支持 SpacemiT IME2 的 GCC ≥ 15
- 模型 — 将 Qwen3-4B Q4_0 的 GGUF 文件放在 `$HOME/models/Qwen3-4B-Q4_0.gguf`

## 准备 SPERT 0.7.2

在新的 Bash 会话中依次执行以下命令。若已在 `/usr/local` 安装该版本，设置 `sp=/usr/local` 后跳到编译步骤。

```bash
sdk=spine-runtime.riscv64.0.7.2.tar.gz
curl -fL "https://github.com/spacemit-com/spine-runtime/releases/download/0.7.2/$sdk" -o "$sdk" &&
echo "00fc10b33a8cd984e2fe4efed8fb7c3b64292e70fabd3ffb4687eaece332af16  $sdk" | sha256sum -c - &&
tar -xzf "$sdk" -C "$HOME" &&
sp="$HOME/spine-runtime.riscv64.0.7.2"
```

## 编译后端和推理工具

递归克隆会一并获取固定版本的 llama.cpp（`b13186`）。

```bash
git clone --branch v0.1.0rc --recurse-submodules https://github.com/flagos-ai/ggml-fl.git ggml-fl-k3 &&
cd ggml-fl-k3 &&
test -f "$sp/include/spert.hpp" && test -e "$sp/lib/libspert.so" &&
cmake -S . -B build-k3 -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DGGML_FLAGOS_SPACEMIT=ON -DGGML_FLAGOS_ILUVATAR=OFF \
  -DFLAGOS_SPACEMIT_SPERT_DIR="$sp" -DLLAMA_BUILD_UI=OFF &&
cmake --build build-k3 --parallel 8 --target ggml-flagos \
  flagos-provider-spacemit llama-bench llama-completion
```

## 确认设备并启动推理

```bash
bin="$PWD/build-k3/bin"
export LD_LIBRARY_PATH="$sp/lib:$bin${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export GGML_BACKEND_PATH="$bin/libggml-flagos.so"
"$bin/llama-bench" --list-devices
```

确认输出包含 `FlagOS:SpacemiT:0`。若只看到 CPU，检查 `$bin` 中是否有 `libflagos-provider-spacemit.so`，并用 `ldd "$bin/libflagos-provider-spacemit.so"` 确认能找到 `libspert.so`。

```bash
"$bin/llama-completion" -m "$HOME/models/Qwen3-4B-Q4_0.gguf" \
  -dev FlagOS:SpacemiT:0 -ngl 99 -t 8 -c 2048 -no-cnv --temp 0 -n 32 \
  -p "Write one sentence about the moon."
```

检查加载日志，确认模型全部 37 层均已卸载至 K3，并且提示词后出现新生成的文本。算子验证、精度对照和单槽服务测试见 [K3 测试指南](https://github.com/flagos-ai/ggml-fl/blob/v0.1.0rc/TESTING_cn.md)。
