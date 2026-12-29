---
title: "sglang0.5.18-metax-maca3.9.0.29"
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
- **芯片型号:** 沐曦 C550
- **宿主机驱动:** 3.3.12
- **容器工具包:** MACA 3.9.0.29
- **模型:** Qwen3.6-27B，示例使用 4 张卡。

## 镜像内容

在四张沐曦 C550 上以 Eager 模式运行 Qwen3.6-27B，使用 FlagCX 进行多卡通信。

### Python

3.12.11

### 应用软件包

- `sglang==0.5.18`
- `sglang-fl==0.4.0`

### 组件版本

| 组件 | 实装版本 |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0+metax3.6` |
| FlagCX | `0.13.0`（沿用基础镜像版本） |
| Triton | `3.6.0` |
| PyTorch | `2.10.0+metax3.9.0.8` |
| torchvision | `0.25.0+metax3.9.0.8` |

## 环境变量

请确认宿主机可访问 /dev/dri 和 /dev/mxcd，示例使用 0 至 3 号卡。

## 启动

**已发布:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-metax-maca3.9.0.29:2.3.0-0.4.0`

在宿主机上拉取镜像。

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-metax-maca3.9.0.29:2.3.0-0.4.0
docker pull "$IMG"
```

### 使用 Docker 启动四卡 Eager 模式

将 `MODEL_DIR` 改为宿主机上存放 Qwen3.6-27B 的绝对路径。在同一终端运行以下命令，模型将挂载到容器内的 `/model`。

```bash
MODEL_DIR=/path/to/model
docker run --rm -it --init \
  --network=host --ipc=host --shm-size=64g \
  --entrypoint="" -w /workspace \
  -e PYTHONDONTWRITEBYTECODE=1 \
  --security-opt label=disable \
  --device /dev/dri \
  --device /dev/mxcd \
  -v "$MODEL_DIR:/model:ro" \
  "$IMG" /bin/bash
```

在容器内启动服务，使用 `TP=4`。

```bash
export SGLANG_PLUGINS=sglang_fl
export SGLANG_SKIP_SGL_KERNEL_VERSION_CHECK=true
export SGLANG_FL_DIST_BACKEND=flagcx
export MACA_SMALL_PAGESIZE_ENABLE=1
export MACA_QUEUE_SCHEDULE_POLICY=1
export MCCL_GRAPH_MIXING_SUPPORT=1
export PYTORCH_ENABLE_PG_HIGH_PRIORITY_STREAM=1
export TRITON_ENABLE_MACA_OPT_MOVE_DOT_OPERANDS_OUT_LOOP=1
export TRITON_ENABLE_MACA_CHAIN_DOT_OPT=1
export CUDA_VISIBLE_DEVICES=0,1,2,3
python3 -m sglang.launch_server \
  --model-path /model \
  --host 127.0.0.1 \
  --trust-remote-code \
  --context-length 32768 \
  --chunked-prefill-size 4096 \
  --max-running-requests 64 \
  --disable-radix-cache \
  --tp-size 4 \
  --mem-fraction-static 0.85 \
  --cuda-graph-backend-prefill disabled \
  --cuda-graph-backend-decode disabled \
  --port 30000 \
  --served-model-name Qwen3.6-27B
```

## 验证

服务就绪后，在宿主机另开终端执行以下命令。

```bash
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/models
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model": "Qwen3.6-27B", "messages": [{"role": "user", "content": "What is 17 + 25?"}], "max_tokens": 2048, "temperature": 0}'
```

确认模型列表包含 `Qwen3.6-27B`，且第二个请求的 `choices[0].message.content` 返回正确结果 `42`。

## 使用限制

示例仅接受本机请求。已验证文本推理，未验证音频和视频解码。在本次测试的沐曦 C550 上，默认采样会触发 Triton 的 MACA 32 位指针错误。请在请求中设置 `temperature` 为 `0`。本示例仅验证了贪心解码。
