---
title: "sglang0.5.18-mthreads-musa4.3.5"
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
- **芯片型号:** S5000
- **宿主机驱动:** 3.3.5-server
- **模型:** Qwen3.6-35B-A3B，示例使用 2 张卡。

## 镜像内容

使用两张 S5000 卡和 FlagCX 运行 Qwen3.6-35B-A3B。

### Python

3.10.12

### 应用软件包

- `sglang==0.5.18`
- `sglang-fl==0.4.0`

### 组件版本

| 组件 | 实装版本 |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0+mthreads3.6` |
| FlagCX | `0.13.0`（沿用基础镜像版本） |
| Triton | `3.6.0` |
| PyTorch | `2.9.0` |
| torch_musa | `2.9.0` |
| sglang-kernel | `0.4.2` |

## 环境变量

容器使用 MUSA 4.3.5。示例将物理卡 0、1 映射到容器内逻辑卡 0、1。将 PYTHONPATH 设为空，确保服务使用已安装的 FlagGems wheel。

## 启动

**已发布:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-mthreads-musa4.3.5:2.3.0-0.4.0`

在宿主机上拉取镜像。

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-mthreads-musa4.3.5:2.3.0-0.4.0
docker pull "$IMG"
```

### 使用摩尔线程容器运行时

将 `MODEL_DIR` 改为宿主机上存放 Qwen3.6-35B-A3B 的绝对路径。在同一终端运行以下命令，模型将挂载到容器内的 `/model`。

```bash
MODEL_DIR=/path/to/model
docker run --rm -it --init \
  --network host --ipc host --shm-size 64g \
  --runtime=mthreads --ulimit memlock=-1:-1 \
  --cap-add SYS_PTRACE --security-opt seccomp=unconfined \
  --tmpfs /tmp:exec \
  -e MTHREADS_DRIVER_CAPABILITIES=all \
  -e MTHREADS_VISIBLE_DEVICES=0,1 \
  -v "$MODEL_DIR:/model:ro" "$IMG" bash
```

在容器内启动服务，使用 `TP=2`。

```bash
export SGLANG_PLUGINS=sglang_fl
export USE_FLAGGEMS=1
export USE_FLAGTUNE=0
export SGLANG_FL_DIST_BACKEND=flagcx
export SGLANG_MUSA_FP32_TP_ALLREDUCE=1
export TORCH_COMPILE_DISABLE=1
export SGLANG_FL_PER_OP='silu_and_mul=flagos;mrotary_embedding=flagos;topk=reference;gemma_rms_norm=reference;fused_moe=vendor;chunk_gated_delta_rule=vendor;fused_recurrent_gated_delta_rule=vendor;fused_recurrent_gated_delta_rule_packed_decode=vendor'
export MUSA_VISIBLE_DEVICES=0,1
export PYTHONPATH=''
python3 -m sglang.launch_server \
  --model-path /model \
  --host 127.0.0.1 \
  --trust-remote-code \
  --tp-size 2 \
  --attention-backend fa3 \
  --sampling-backend pytorch \
  --page-size 1 \
  --disable-radix-cache \
  --context-length 32768 \
  --chunked-prefill-size 4096 \
  --max-running-requests 64 \
  --mem-fraction-static 0.65 \
  --cuda-graph-backend-prefill disabled \
  --cuda-graph-backend-decode full \
  --cuda-graph-max-bs 4 \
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

本例在两张 S5000 上使用 TP2。容器命令启用 SYS_PTRACE 并关闭默认 seccomp 配置，仅在经授权的隔离主机上运行。
