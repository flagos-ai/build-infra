---
title: "sglang0.5.18-ascend-cann9.2.1"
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

- **架构:** aarch64
- **芯片型号:** 昇腾 910 系列
- **宿主机驱动:** 25.5.0
- **容器工具包:** CANN 9.2.1
- **模型:** Qwen3.6-35B-A3B，示例使用 4 张卡。

## 镜像内容

在四个逻辑 NPU 上以 Eager 模式运行 Qwen3.6-35B-A3B，使用 FlagCX 进行多卡通信。

### Python

3.12.13

### 应用软件包

- `sglang==0.5.18`
- `sglang-fl==0.4.0`

### 组件版本

| 组件 | 实装版本 |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0+ascend3.5` |
| FlagCX | `0.15.0+cann9.2.1` |
| Triton | `3.5.1` |
| PyTorch | `2.13.0+cpu` |
| torch_npu | `2.13.0` |
| torchvision | `0.28.0+cpu` |

## 环境变量

使用已配置 ascend 运行时的 Docker 主机。测试主机有 16 个逻辑设备，服务使用 0 至 3 号。请保留镜像内的 /flagos 虚拟环境和当前工作目录 /workspace。服务的模型别名为 default。

## 启动

**已发布:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-ascend-cann9.2.1:2.3.0-0.4.0`

在宿主机上拉取镜像。

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-ascend-cann9.2.1:2.3.0-0.4.0
docker pull "$IMG"
```

### 使用 Docker 启动四卡 Eager 模式

将 `MODEL_DIR` 改为宿主机上存放 Qwen3.6-35B-A3B 的绝对路径。在同一终端运行以下命令，模型将挂载到容器内的 `/model`。

```bash
MODEL_DIR=/path/to/model
docker run --rm -it --init \
  --runtime=ascend --network=host --ipc=host --shm-size=64g \
  --entrypoint="" -w /workspace \
  -e PYTHONDONTWRITEBYTECODE=1 \
  --privileged --cap-add SYS_PTRACE --security-opt seccomp=unconfined \
  --device /dev/davinci0 \
  --device /dev/davinci1 \
  --device /dev/davinci2 \
  --device /dev/davinci3 \
  --device /dev/davinci4 \
  --device /dev/davinci5 \
  --device /dev/davinci6 \
  --device /dev/davinci7 \
  --device /dev/davinci8 \
  --device /dev/davinci9 \
  --device /dev/davinci10 \
  --device /dev/davinci11 \
  --device /dev/davinci12 \
  --device /dev/davinci13 \
  --device /dev/davinci14 \
  --device /dev/davinci15 \
  --device /dev/davinci_manager \
  --device /dev/devmm_svm \
  --device /dev/hisi_hdc \
  -v /usr/local/Ascend/driver:/usr/local/Ascend/driver \
  -v /usr/local/sbin:/usr/local/sbin \
  -v /etc/ascend_install.info:/etc/ascend_install.info \
  -v /var/queue_schedule:/var/queue_schedule \
  -v "$MODEL_DIR:/model:ro" \
  "$IMG" /bin/bash
```

在容器内启动服务，使用 `TP=4`。

```bash
export SGLANG_PLUGINS=sglang_fl
export USE_FLAGGEMS=1
export USE_FLAGTUNE=0
export SGLANG_SET_CPU_AFFINITY=1
export GLOO_SOCKET_IFNAME=lo
export HCCL_HOST_SOCKET_PORT_RANGE=auto
export HCCL_NPU_SOCKET_PORT_RANGE=auto
export SGLANG_FL_WATCHDOG_DIAG=1
export SGLANG_FL_DIST_BACKEND=flagcx
export HCCL_DETERMINISTIC=true
export SGLANG_DEEPEP_NUM_MAX_DISPATCH_TOKENS_PER_RANK=128
export SGLANG_FL_PER_OP='silu_and_mul=flagos;mrotary_embedding=flagos;topk=vendor;gemma_rms_norm=vendor;fused_moe=vendor;chunk_gated_delta_rule=vendor'
export HCCL_BUFFSIZE=1000
export HCCL_OP_EXPANSION_MODE=AIV
export STREAMS_PER_DEVICE=32
export SGLANG_ENABLE_OVERLAP_PLAN_STREAM=1
export SGLANG_NPU_USE_MULTI_STREAM=1
export ASCEND_RT_VISIBLE_DEVICES=0,1,2,3
python3 -m sglang.launch_server \
  --model-path /model \
  --host 127.0.0.1 \
  --trust-remote-code \
  --tp-size 4 \
  --pp-size 1 \
  --attention-backend ascend \
  --device npu \
  --dtype bfloat16 \
  --context-length 32768 \
  --mem-fraction-static 0.8 \
  --max-running-requests 64 \
  --cuda-graph-backend-prefill disabled \
  --cuda-graph-backend-decode disabled \
  --disable-radix-cache \
  --served-model-name default \
  --port 30000
```

## 验证

服务就绪后，在宿主机另开终端执行以下命令。

```bash
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/models
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model": "default", "messages": [{"role": "user", "content": "What is 17 + 25?"}], "max_tokens": 2048}'
```

确认模型列表包含 `default`，且第二个请求的 `choices[0].message.content` 返回正确结果 `42`。

## 使用限制

本示例使用特权容器，允许访问全部设备，并挂载宿主机驱动和系统目录。仅在经授权的专用主机上使用可信模型。服务只接受本机请求。已验证文本和四图输入，未安装音频解码所需的 torchcodec。
