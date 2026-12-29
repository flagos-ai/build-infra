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

## Prerequisites

- **Architecture:** x86_64
- **Chip models:** PPU-ZW810E
- **Host driver:** 2.1.1-rbd225
- **Model:** Qwen3.6-35B-A3B. This example uses 2 devices.

## Image contents

Run Qwen3.6-35B-A3B in eager mode on two PPUs with FlagGems for MoE operations.

### Python

3.12.3

### Application package

- `sglang==0.5.18`
- `sglang-fl==0.4.0`

### Component versions

| Component | Installed version |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0+ppu3.6` |
| FlagCX | `0.15.0+ppu2.1.0` |
| Triton | `3.6.0` |
| PyTorch | `2.10.0` |

## Environment

Start the server in /workspace to load the installed plugin. The example uses devices 0 and 1, preserves the FlagCX path in the image and disables graph execution for prefill and decode. The table lists the Python package version of FlagCX.

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-thead-ppu2.1.0:2.3.0-0.4.0`

Pull the image on the host.

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-thead-ppu2.1.0:2.3.0-0.4.0
docker pull "$IMG"
```

### Run in eager mode on two PPUs with Docker

Set `MODEL_DIR` to the absolute path of the Qwen3.6-35B-A3B directory on the host. In the same terminal, run the following command to mount it at `/model` inside the container.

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

Start the server in the container with `TP=2`.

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

## Verify

Once the server is ready, open another terminal on the host and run the following commands.

```bash
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/models
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model": "Qwen3.6-35B-A3B", "messages": [{"role": "user", "content": "What is 17 + 25?"}], "max_tokens": 2048}'
```

Check that the model list includes `Qwen3.6-35B-A3B` and that `choices[0].message.content` in the second response gives the correct result, `42`.

## Limitations

The privileged container mounts the host /dev directory. Use an authorized dedicated host and a trusted model. The server listens on the loopback interface. The first test covered text inference and short workloads. Long-term stability and video decoding were not tested.
