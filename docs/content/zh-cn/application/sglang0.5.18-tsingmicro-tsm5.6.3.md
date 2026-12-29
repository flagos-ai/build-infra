---
title: "sglang0.5.18-tsingmicro-tsm5.6.3"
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
- **芯片型号:** 清微 TX8110
- **宿主机驱动:** 5.6.3.1112
- **模型:** Qwen3.6-27B，示例使用 2 张卡。

## 镜像内容

示例使用两张清微 TX8110，以 BF16 Eager 模式启动 Qwen3.6-27B。部分文本输出重复且被截断，四图颜色识别也有误，详见下方限制。

### Python

3.10.12

### 应用软件包

- `sglang==0.5.18`
- `sglang-fl==0.4.0`

### 组件版本

| 组件 | 实装版本 |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0+tsingmicro3.6` |
| FlagCX | `0.13.0+20260827.0beba7a`（沿用基础镜像版本） |
| Triton | `3.6.0` |
| PyTorch | `2.11.0+cpu` |
| torch_txda | `0.1.0+20260928.845115f2` |
| torchvision | `0.26.0+cpu` |
| txops | `0.1.0+20260508.60287151` |

## 环境变量

请确认宿主机上的 `/dev/accel_drv_mgr`、`/dev/accel/dev-2` 和 `/dev/accel/dev-3` 可用。示例将两个计算设备映射为容器内的逻辑设备 0 和 1，并只读挂载宿主机的 `/usr/local/kuiper/lib` 和 `/usr/local/kuiper/tsm8-profiler/lib`。请先确认两个目录均已安装对应的库。本次提供的新版 FlagCX wheel 适用于 Python 3.12，本镜像使用 Python 3.10，因此保留基础镜像中的 FlagCX。服务只接受本机请求。

## 启动

**已发布:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-tsingmicro-tsm5.6.3:2.3.0-0.4.0`

在宿主机上拉取镜像。

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-tsingmicro-tsm5.6.3:2.3.0-0.4.0
docker pull "$IMG"
```

### 使用 Docker 启动双卡 Eager 模式

将 `MODEL_DIR` 改为宿主机上存放 Qwen3.6-27B 的绝对路径。在同一终端运行以下命令，模型将挂载到容器内的 `/model`。

```bash
MODEL_DIR=/path/to/model
docker run --rm -it --init \
  --runtime=runc --network=host --ipc=private --shm-size=32g \
  --entrypoint="" -w /workspace \
  -e PYTHONDONTWRITEBYTECODE=1 \
  -e SGLANG_PLUGINS=sglang_fl \
  -e SGLANG_FL_DIST_BACKEND=flagcx \
  --device /dev/accel_drv_mgr \
  --device /dev/accel/dev-2 \
  --device /dev/accel/dev-3 \
  -e TXDA_VISIBLE_DEVICES=0,1 \
  -v /usr/local/kuiper/lib:/usr/local/kuiper/lib:ro \
  -v /usr/local/kuiper/tsm8-profiler/lib:/usr/local/kuiper/tsm8-profiler/lib:ro \
  -v "$MODEL_DIR:/model:ro" \
  "$IMG" /bin/bash
```

在容器内启动服务，使用 `TP=2`。

```bash
export SGLANG_PLATFORM=sglang_fl
export SGLANG_FL_PLATFORM=txda
export SGLANG_FL_PER_OP='silu_and_mul=reference;mrotary_embedding=reference;gemma_rms_norm=vendor;chunk_gated_delta_rule=vendor;fused_recurrent_gated_delta_rule_packed_decode=vendor;topk=vendor;fused_moe=vendor'
export TX_LOG_LEVEL=error
export SGLANG_NAN_TRACE=0
export SGLANG_WARMUP_TIMEOUT=1800
export SGLANG_ENABLE_STRICT_MEM_CHECK_DURING_IDLE=1
export TORCHDYNAMO_DISABLE=1
export TXDA_VISIBLE_DEVICES=0,1
python3 -m sglang.launch_server \
  --model-path /model \
  --host 127.0.0.1 \
  --trust-remote-code \
  --context-length 32768 \
  --chunked-prefill-size 4096 \
  --max-running-requests 64 \
  --disable-radix-cache \
  --tp-size 2 \
  --mem-fraction-static 0.7 \
  --device txda \
  --dtype bfloat16 \
  --mm-attention-backend triton_attn \
  --disable-fast-image-processor \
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
  -d '{"model": "Qwen3.6-27B", "messages": [{"role": "user", "content": "What is 17 + 25?"}], "max_tokens": 96, "temperature": 0, "chat_template_kwargs": {"enable_thinking": false}}'
```

确认模型列表包含 `Qwen3.6-27B`，且第二个请求的 `choices[0].message.content` 返回正确结果 `42`。

## 使用限制

在 Qwen3.6-27B、TP2 下，关闭思考模式并使用贪心解码（`temperature=0`，`max_tokens=96`）时，6 项文本冒烟测试仅通过 4 项。自我介绍和列举水果两题均出现重复输出，达到 96 个输出 token 的上限后被截断（`finish_reason=length`）。使用相同组件和启动参数独立补测时，模型未能按顺序识别四张纯色图。短压中两个请求都成功，但生成速度较慢（输入 256、输出上限 16、并发 2，平均首字延迟约 68 秒，输出吞吐约 0.19 token/s）。Math500 抽测 5 题，5 个回答都达到 512 个输出 token 的上限并被截断，判分为 0/5。这次抽测仅用于检查推理流程。
