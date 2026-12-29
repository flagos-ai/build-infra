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

## Prerequisites

- **Architecture:** x86_64
- **Chip models:** Tsingmicro TX8110
- **Host driver:** 5.6.3.1112
- **Model:** Qwen3.6-27B. This example uses 2 devices.

## Image contents

This example starts Qwen3.6-27B in BF16 eager mode on two Tsingmicro TX8110 devices. Some text responses repeated until truncated. The model also misidentified colors in a four-image test. See Limitations below.

### Python

3.10.12

### Application package

- `sglang==0.5.18`
- `sglang-fl==0.4.0`

### Component versions

| Component | Installed version |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0+tsingmicro3.6` |
| FlagCX | `0.13.0+20260827.0beba7a` (from the base image) |
| Triton | `3.6.0` |
| PyTorch | `2.11.0+cpu` |
| torch_txda | `0.1.0+20260928.845115f2` |
| torchvision | `0.26.0+cpu` |
| txops | `0.1.0+20260508.60287151` |

## Environment

Make sure the host provides `/dev/accel_drv_mgr`, `/dev/accel/dev-2` and `/dev/accel/dev-3`. The two compute devices appear as logical devices 0 and 1 inside the container. Check that the host libraries are installed in `/usr/local/kuiper/lib` and `/usr/local/kuiper/tsm8-profiler/lib` before mounting both directories read-only. The newer FlagCX wheel targets Python 3.12. This image uses Python 3.10 and keeps FlagCX from the base image. The server accepts local requests only.

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-tsingmicro-tsm5.6.3:2.3.0-0.4.0`

Pull the image on the host.

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-tsingmicro-tsm5.6.3:2.3.0-0.4.0
docker pull "$IMG"
```

### Run in eager mode on two devices with Docker

Set `MODEL_DIR` to the absolute path of the Qwen3.6-27B directory on the host. In the same terminal, run the following command to mount it at `/model` inside the container.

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

Start the server in the container with `TP=2`.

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

## Verify

Once the server is ready, open another terminal on the host and run the following commands.

```bash
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/models
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model": "Qwen3.6-27B", "messages": [{"role": "user", "content": "What is 17 + 25?"}], "max_tokens": 96, "temperature": 0, "chat_template_kwargs": {"enable_thinking": false}}'
```

Check that the model list includes `Qwen3.6-27B` and that `choices[0].message.content` in the second response gives the correct result, `42`.

## Limitations

At TP2 with thinking off and `temperature=0`, 4 of 6 text tests passed. The introduction and fruit-list replies repeated until truncated at 96 tokens. In separate checks with the same setup, the model misidentified four colors. Both load-test requests succeeded (256 input tokens, 16 output limit, concurrency 2), with a mean time to first token of 68 s and throughput of 0.19 tokens/s. Some of the five Math500 responses hit the 512-token limit. This is a workflow check only.
