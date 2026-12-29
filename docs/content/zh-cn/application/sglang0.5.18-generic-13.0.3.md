---
title: "sglang0.5.18-generic-13.0.3"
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
- **芯片型号:** 通用 GPU
- **宿主机驱动:** 580.159.03
- **容器工具包:** 1.19.0-1
- **模型:** Qwen3.6-35B-A3B，示例使用 2 张卡。

## 镜像内容

通过 SGLang 和 sglang-fl 在两张通用 GPU 上运行 Qwen3.6-35B-A3B，提供本地对话接口。

### Python

3.12.3

### 应用软件包

- `sglang==0.5.18`
- `sglang-fl==0.4.0`

### 组件版本

| 组件 | 实装版本 |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0` |
| FlagCX | 未安装 Python 包 |
| Triton | `3.6.0` |
| PyTorch | `2.13.0+cu130` |

此镜像沿用基础镜像的通信配置，未安装 FlagCX Python 包。

## 环境变量

容器使用 NCCL 通信。此示例将宿主机的 4、5 号卡映射为容器内的 0、1 号卡。请先确认已分配的两张卡空闲，按需修改设备编号。

## 启动

**已发布:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-generic-13.0.3:2.3.0-0.4.0`

在宿主机上拉取镜像。

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-generic-13.0.3:2.3.0-0.4.0
docker pull "$IMG"
```

### 使用 Docker 启动双卡图模式

将 `MODEL_DIR` 改为宿主机上存放 Qwen3.6-35B-A3B 的绝对路径。在同一终端运行以下命令，模型将挂载到容器内的 `/model`。

```bash
MODEL_DIR=/path/to/model
docker run --rm -it --init \
  --runtime=runc --network=host --ipc=host --shm-size=64g \
  --entrypoint="" -w /workspace \
  -e PYTHONDONTWRITEBYTECODE=1 \
  --gpus '"device=4,5"' \
  -v "$MODEL_DIR:/model:ro" \
  "$IMG" /bin/bash
```

在容器内启动服务，使用 `TP=2`。

```bash
export SGLANG_PLUGINS=sglang_fl
export USE_FLAGGEMS=1
export USE_FLAGTUNE=0
export SGLANG_FL_DIST_BACKEND=nccl
export ATTENTION_BACKEND=triton
export SGLANG_FL_FLAGOS_BLACKLIST=slice,masked_scatter_,index_put_,_index_put_impl_,count_nonzero,mm
python3 -m sglang.launch_server \
  --model-path /model \
  --host 127.0.0.1 \
  --trust-remote-code \
  --tp-size 2 \
  --context-length 262144 \
  --mem-fraction-static 0.85 \
  --chunked-prefill-size 4096 \
  --max-running-requests 64 \
  --attention-backend triton \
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

本示例使用可信模型目录，服务只接受本机请求。首轮已验证文本和四图输入，未验证视频解码。
