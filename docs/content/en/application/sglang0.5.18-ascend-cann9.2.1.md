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

## Prerequisites

- **Architecture:** aarch64
- **Chip models:** Ascend 910 series
- **Host driver:** 25.5.0
- **Container toolkit:** CANN 9.2.1
- **Model:** Qwen3.6-35B-A3B. This example uses 4 devices.

## Image contents

Run Qwen3.6-35B-A3B in eager mode on four logical NPUs with FlagCX for communication.

### Python

3.12.13

### Application package

- `sglang==0.5.18`
- `sglang-fl==0.4.0`

### Component versions

| Component | Installed version |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0+ascend3.5` |
| FlagCX | `0.15.0+cann9.2.1` |
| Triton | `3.5.1` |
| PyTorch | `2.13.0+cpu` |
| torch_npu | `2.13.0` |
| torchvision | `0.28.0+cpu` |

## Environment

Use Docker with the ascend runtime configured. The test host exposes 16 logical devices. The server selects devices 0 through 3. Keep the /flagos virtual environment and use /workspace as the working directory. The served model name is default.

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-ascend-cann9.2.1:2.3.0-0.4.0`

Pull the image on the host.

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-ascend-cann9.2.1:2.3.0-0.4.0
docker pull "$IMG"
```

### Run in eager mode on four logical NPUs with Docker

Set `MODEL_DIR` to the absolute path of the Qwen3.6-35B-A3B directory on the host. In the same terminal, run the following command to mount it at `/model` inside the container.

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

Start the server in the container with `TP=4`.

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

## Verify

Once the server is ready, open another terminal on the host and run the following commands.

```bash
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/models
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model": "default", "messages": [{"role": "user", "content": "What is 17 + 25?"}], "max_tokens": 2048}'
```

Check that the model list includes `default` and that `choices[0].message.content` in the second response gives the correct result, `42`.

## Limitations

The privileged container can access all devices and mounts host driver and system directories. Use a trusted model on an authorized dedicated host. The server only accepts local requests. Text and a four-image input were tested. The torchcodec dependency for audio decoding is absent.
