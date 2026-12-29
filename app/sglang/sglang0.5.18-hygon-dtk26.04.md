## Prerequisites

- **Architecture:** x86_64
- **Chip models:** Hygon BW1101
- **Host driver:** 6.4.2-V2.1.0
- **Container toolkit:** DTK 26.04
- **Model:** Qwen3.6-35B-A3B. This example uses 2 devices.

## Image contents

Serve Qwen3.6-35B-A3B on two Hygon BW1101 devices with eager prefill and graph decoding.

### Python

3.10.20

### Application package

- `sglang==0.5.18+flagos.hcu1`
- `sglang-fl==0.4.0`

### Component versions

| Component | Installed version |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0+hcu3.6` |
| FlagCX | `0.14.1+dtk2604` |
| Triton | `3.6.0` |
| PyTorch | `2.10.0+das.opt1.dtk2604.2608131652.g28498c` |
| torchvision | `0.25.0+das185.dtk2604.torch2100.2608130858.gdcd044` |
| sglang-kernel | `0.4.2.post2+das.dtk2604.torch2100.2607100943.gd00664` |

This image retains FlagCX 0.14.1+dtk2604 from the base image.

## Environment

This example uses RCCL for communication across devices. The backend name at launch is `nccl`. No additional FlagCX installation is needed.

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-hygon-dtk26.04:2.3.0-0.4.0`

Pull the image on the host.

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-hygon-dtk26.04:2.3.0-0.4.0
docker pull "$IMG"
```

### Run on two devices with Docker

Set `MODEL_DIR` to the absolute path of the Qwen3.6-35B-A3B directory on the host. In the same terminal, run the following command to mount it at `/model` inside the container.

```bash
MODEL_DIR=/path/to/model
docker run --rm -it --init \
  --network=host --ipc=host --shm-size=64g \
  --entrypoint="" -w /workspace \
  -e PYTHONDONTWRITEBYTECODE=1 \
  --security-opt label=disable \
  --cap-add SYS_PTRACE \
  -v /opt/hyhal:/opt/hyhal:ro \
  --device /dev/kfd \
  --device /dev/mkfd \
  --device /dev/dri \
  -v "$MODEL_DIR:/model:ro" \
  "$IMG" /bin/bash
```

Start the server in the container with `TP=2`.

```bash
export TORCH_DEVICE_BACKEND_AUTOLOAD=0
export SGLANG_PLUGINS=sglang_fl
export USE_FLAGGEMS=1
export USE_FLAGTUNE=0
export ATTENTION_BACKEND=hcu
export SGLANG_FL_FLAGOS_BLACKLIST=count_nonzero,cumsum,layer_norm
export HIP_VISIBLE_DEVICES=0,1
python3 -m sglang.launch_server \
  --model-path /model \
  --host 127.0.0.1 \
  --trust-remote-code \
  --tp-size 2 \
  --pp-size 1 \
  --page-size 64 \
  --disable-radix-cache \
  --context-length 32768 \
  --mem-fraction-static 0.75 \
  --max-running-requests 64 \
  --chunked-prefill-size 4096 \
  --dtype bfloat16 \
  --kv-cache-dtype bfloat16 \
  --attention-backend hcu \
  --moe-runner-backend triton \
  --disable-custom-all-reduce \
  --cuda-graph-backend-prefill disabled \
  --cuda-graph-backend-decode full \
  --cuda-graph-max-bs-decode 16 \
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

With thinking enabled by default, the model answered 10 of 15 Math500 questions correctly and hit the 16384-token output limit on five. Setting `chat_template_kwargs.enable_thinking=false` only for the evaluation requests yielded 15 correct answers on the same questions without truncation. Both runs used concurrency 8 and identical server settings.

## Changelog

### 2.3.0-0.4.0

*2026-12-29 05:19:09*

Serve Qwen3.6-35B-A3B on two Hygon BW1101 devices using RCCL, eager prefill and graph decoding.

### 2.1.2-0.1.dev1_g440208beb

*2026-09-08 00:00:00*

sglang 0.5.18 on hygon DTK 26.04. sglang-plugin-FL PR 98: make sglang serve on the CUDA-alias runtime.
