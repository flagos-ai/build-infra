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

## Prerequisites

- **Architecture:** x86_64
- **Chip models:** S5000
- **Host driver:** 3.3.5-server
- **Model:** Qwen3.6-35B-A3B. This example uses 2 devices.

## Image contents

Serve Qwen3.6-35B-A3B on two S5000 devices using FlagCX.

### Python

3.10.12

### Application package

- `sglang==0.5.18`
- `sglang-fl==0.4.0`

### Component versions

| Component | Installed version |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0+mthreads3.6` |
| FlagCX | `0.13.0` (from the base image) |
| Triton | `3.6.0` |
| PyTorch | `2.9.0` |
| torch_musa | `2.9.0` |
| sglang-kernel | `0.4.2` |

## Environment

The container uses MUSA 4.3.5. This example maps physical devices 0 and 1 to logical devices 0 and 1. Clear PYTHONPATH so the server loads the installed FlagGems wheel.

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-mthreads-musa4.3.5:2.3.0-0.4.0`

Pull the image on the host.

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-mthreads-musa4.3.5:2.3.0-0.4.0
docker pull "$IMG"
```

### Using the Moore Threads container runtime

Set `MODEL_DIR` to the absolute path of the Qwen3.6-35B-A3B directory on the host. In the same terminal, run the following command to mount it at `/model` inside the container.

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

Start the server in the container with `TP=2`.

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

This example uses TP2 on two S5000 devices. The container command grants SYS_PTRACE and disables the default seccomp profile. Run it only on an approved, isolated host.
