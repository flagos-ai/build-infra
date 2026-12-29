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

## Prerequisites

- **Architecture:** x86_64
- **Chip models:** Generic GPU
- **Host driver:** 580.159.03
- **Container toolkit:** 1.19.0-1
- **Model:** Qwen3.6-35B-A3B. This example uses 2 devices.

## Image contents

Serve Qwen3.6-35B-A3B on two generic GPUs with SGLang and sglang-fl through a local chat endpoint.

### Python

3.12.3

### Application package

- `sglang==0.5.18`
- `sglang-fl==0.4.0`

### Component versions

| Component | Installed version |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0` |
| FlagCX | Python package not installed |
| Triton | `3.6.0` |
| PyTorch | `2.13.0+cu130` |

This image retains the base image's communication configuration without the FlagCX Python package.

## Environment

The container uses NCCL. This example maps host devices 4 and 5 to devices 0 and 1 in the container. Select two allocated, idle GPUs before you start.

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-generic-13.0.3:2.3.0-0.4.0`

Pull the image on the host.

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-generic-13.0.3:2.3.0-0.4.0
docker pull "$IMG"
```

### Run in graph mode on two GPUs with Docker

Set `MODEL_DIR` to the absolute path of the Qwen3.6-35B-A3B directory on the host. In the same terminal, run the following command to mount it at `/model` inside the container.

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

Start the server in the container with `TP=2`.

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

Use a trusted model directory. The server listens on the loopback interface. The first test covered text and a four-image request. Video decoding was not tested.
