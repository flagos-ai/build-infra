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

## Prerequisites

- **Architecture:** x86_64
- **Chip models:** MetaX C550
- **Host driver:** 3.3.12
- **Container toolkit:** MACA 3.9.0.29
- **Model:** Qwen3.6-27B. This example uses 4 devices.

## Image contents

Run Qwen3.6-27B in eager mode on four MetaX C550 devices using FlagCX for communication.

### Python

3.12.11

### Application package

- `sglang==0.5.18`
- `sglang-fl==0.4.0`

### Component versions

| Component | Installed version |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0+metax3.6` |
| FlagCX | `0.13.0` (from the base image) |
| Triton | `3.6.0` |
| PyTorch | `2.10.0+metax3.9.0.8` |
| torchvision | `0.25.0+metax3.9.0.8` |

## Environment

Make sure /dev/dri and /dev/mxcd are available on the host. The example uses devices 0 through 3.

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-metax-maca3.9.0.29:2.3.0-0.4.0`

Pull the image on the host.

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-metax-maca3.9.0.29:2.3.0-0.4.0
docker pull "$IMG"
```

### Run in eager mode on four devices with Docker

Set `MODEL_DIR` to the absolute path of the Qwen3.6-27B directory on the host. In the same terminal, run the following command to mount it at `/model` inside the container.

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

Start the server in the container with `TP=4`.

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

## Verify

Once the server is ready, open another terminal on the host and run the following commands.

```bash
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/models
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model": "Qwen3.6-27B", "messages": [{"role": "user", "content": "What is 17 + 25?"}], "max_tokens": 2048, "temperature": 0}'
```

Check that the model list includes `Qwen3.6-27B` and that `choices[0].message.content` in the second response gives the correct result, `42`.

## Limitations

The server accepts local requests only. Text inference was tested. Audio and video decoding were not evaluated. On the tested MetaX C550 system, default sampling triggered a 32-bit pointer error in the Triton MACA backend. Set `temperature` to `0` in the request. This example was verified only with greedy decoding.
