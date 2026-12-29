---
title: "sglang0.5.18-thead-ppu2.1.0"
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

## 前置条件

- **架构:** x86_64
- **芯片型号:** PPU-ZW810E
- **宿主机驱动:** 2.1.1-rbd225
- **模型:** Qwen3.6-35B-A3B，示例使用 2 张卡。

## 镜像内容

在两张 PPU 上以 Eager 模式运行 Qwen3.6-35B-A3B，使用 FlagGems 执行 MoE 算子。

### Python

3.12.3

### 应用软件包

- `sglang==0.5.18`
- `sglang-fl==0.4.0`

### 组件版本

| 组件 | 实装版本 |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0+ppu3.6` |
| FlagCX | `0.15.0+ppu2.1.0` |
| Triton | `3.6.0` |
| PyTorch | `2.10.0` |

## 环境变量

在 /workspace 下启动服务以加载已安装的插件。示例使用 0、1 号卡，保留镜像内的 FlagCX 路径，并关闭预填充和解码阶段的图执行。表中 FlagCX 版本为 Python 包版本。

## 启动

**已发布:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-thead-ppu2.1.0:2.3.0-0.4.0`

在宿主机上拉取镜像。

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-thead-ppu2.1.0:2.3.0-0.4.0
docker pull "$IMG"
```

### 使用 Docker 启动双卡 Eager 模式

将 `MODEL_DIR` 改为宿主机上存放 Qwen3.6-35B-A3B 的绝对路径。在同一终端运行以下命令，模型将挂载到容器内的 `/model`。

```bash
MODEL_DIR=/path/to/model
docker run --rm -it --init \
  --runtime=runc --network=host --ipc=host --shm-size=64g \
  --entrypoint="" -w /workspace \
  -e PYTHONDONTWRITEBYTECODE=1 \
  --privileged -v /dev:/dev \
  -e XPU_VISIBLE_DEVICES=all \
  -e XPU_DEVICE_ORDER=PCI_BUS_ID \
  -e UMD_PLATFORM_TYPE=1 \
  -e HGGC_DRIVER_CANDIDATE=UMD \
  -v "$MODEL_DIR:/model:ro" \
  "$IMG" /bin/bash
```

在容器内启动服务，使用 `TP=2`。

```bash
export FLAGCX_PATH=/sgl-workspace/FlagCX
export SGLANG_PLATFORM=sglang_fl
export SGLANG_PLUGINS=sglang_fl
export USE_FLAGGEMS=1
export SGLANG_FL_OOT_ENABLED=1
export SGLANG_FL_PREFER=flagos
export SGLANG_FL_THEAD_MOE_FLAGGEMS=1
export SGLANG_FL_DIST_BACKEND=flagcx
export SGLANG_IS_FLASHINFER_AVAILABLE=false
export SGLANG_SKIP_SGL_KERNEL_VERSION_CHECK=1
export SGLANG_FL_FLAGOS_BLACKLIST=_foreach_copy_
export CUDA_VISIBLE_DEVICES=0,1
python3 -m sglang.launch_server \
  --model-path /model \
  --host 127.0.0.1 \
  --trust-remote-code \
  --context-length 32768 \
  --chunked-prefill-size 4096 \
  --max-running-requests 64 \
  --disable-radix-cache \
  --tp-size 2 \
  --mem-fraction-static 0.8 \
  --cuda-graph-backend-prefill disabled \
  --cuda-graph-backend-decode disabled \
  --port 30000 \
  --served-model-name Qwen3.6-35B-A3B
```

## 验证

服务就绪后，在宿主机另开终端执行以下命令。

```bash
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/models
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model": "Qwen3.6-35B-A3B", "messages": [{"role": "user", "content": "What is 17 + 25?"}], "max_tokens": 2048}'
```

确认模型列表包含 `Qwen3.6-35B-A3B`，且第二个请求的 `choices[0].message.content` 返回正确结果 `42`。

## 使用限制

此命令以特权模式挂载宿主机 /dev，仅适用于经授权的专用主机和可信模型。服务只接受本机请求。首轮覆盖文本推理与短时负载，未验证长时间稳定性或视频解码。
