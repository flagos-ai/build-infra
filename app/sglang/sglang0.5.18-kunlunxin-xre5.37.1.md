## Prerequisites

- **Architecture:** x86_64
- **Chip models:** P800
- **Host driver:** 5.37.1.0
- **Model:** Qwen3.6-27B. This example uses 4 devices.

## Image contents

Serve Qwen3.6-27B on four P800 devices using the MRoPE reference implementation.

### Python

3.10.12

### Application package

- `sglang==0.5.18`
- `sglang-fl==0.4.0`

### Component versions

| Component | Installed version |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0+xpu3.6` |
| FlagCX | `0.0.0+g9e42db3` (from the base image) |
| Triton | `3.6.0` |
| PyTorch | `2.9.0` |
| sglang-kernel | `0.4.2.post2+d4466f4499` |

## Environment

The test host has eight P800 devices and XPU-RT 5.37.1. Set XPU_VISIBLE_DEVICES and CUDA_VISIBLE_DEVICES to the same four device IDs. The example uses mrotary_embedding=reference to avoid empty answers observed with the default MRoPE implementation. Keep all six entries because SGLANG_FL_PER_OP replaces the entire operator configuration.

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-kunlunxin-xre5.37.1:2.3.0-0.4.0`

Pull the image on the host.

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-kunlunxin-xre5.37.1:2.3.0-0.4.0
docker pull "$IMG"
```

### Running the four-device service with Docker

Set `MODEL_DIR` to the absolute path of the Qwen3.6-27B directory on the host. In the same terminal, run the following command to mount it at `/model` inside the container.

```bash
MODEL_DIR=/path/to/model
docker run --rm -it --init --runtime=runc \
  --network host --ipc host --shm-size 64g \
  --privileged --cap-add=SYS_PTRACE \
  --security-opt=seccomp=unconfined --security-opt=label=disable \
  --ulimit=memlock=-1 --ulimit=nofile=120000 --ulimit=stack=67108864 \
  --group-add 44 \
  --device /dev/xpu0 --device /dev/xpu1 --device /dev/xpu2 --device /dev/xpu3 \
  --device /dev/xpu4 --device /dev/xpu5 --device /dev/xpu6 --device /dev/xpu7 \
  --device /dev/xpuctrl --device /dev/fuse \
  -v "$MODEL_DIR:/model:ro" "$IMG" bash
```

Start the server in the container with `TP=4`.

```bash
export XPU_VISIBLE_DEVICES=4,5,6,7
export CUDA_VISIBLE_DEVICES=4,5,6,7
export SGLANG_PLATFORM=sglang_fl
export SGLANG_PLUGINS=sglang_fl
export USE_FLAGGEMS=1
export SGLANG_FL_DIST_BACKEND=flagcx
export SGLANG_SKIP_SGL_KERNEL_VERSION_CHECK=1
export SGLANG_FORCE_COARSE_WAR_BARRIER=1
export SGLANG_FL_PER_OP='topk=reference;gemma_rms_norm=reference;fused_moe=vendor;chunk_gated_delta_rule=vendor;fused_recurrent_gated_delta_rule_packed_decode=vendor;mrotary_embedding=reference'
python3 -m sglang.launch_server \
  --model-path /model --host 127.0.0.1 --trust-remote-code \
  --context-length 32768 --chunked-prefill-size 4096 \
  --max-running-requests 64 --disable-radix-cache --tp-size 4 \
  --mem-fraction-static 0.75 --watchdog-timeout 3600 --page-size 1 \
  --attention-backend kunlunxin --sampling-backend pytorch \
  --mm-attention-backend sdpa --reasoning-parser qwen3 \
  --cuda-graph-backend-prefill disabled --cuda-graph-backend-decode full \
  --cuda-graph-max-bs-decode 16 --port 30000 --served-model-name Qwen3.6-27B
```

## Verify

Once the server is ready, open another terminal on the host and run the following commands.

```bash
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/models
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model": "Qwen3.6-27B", "messages": [{"role": "user", "content": "What is 17 + 25?"}], "max_tokens": 2048}'
```

Check that the model list includes `Qwen3.6-27B` and that `choices[0].message.content` in the second response gives the correct result, `42`.

## Limitations

This command starts a privileged container with access to eight devices. The service uses devices 4 through 7. Run it only on an approved, isolated host. Long reasoning may repeat or end without a final answer. In a small GPQA check, six of eight answers were correct with thinking enabled. One request reached the output limit without a final answer. With `"chat_template_kwargs": {"enable_thinking": false}` set only in the evaluation requests, all eight answers were correct and finished normally.

## Changelog

### 2.3.0-0.4.0

*2026-12-29 05:43:35*

Serve Qwen3.6-27B on four P800 devices with the reference MRoPE implementation to avoid empty answers.

### 2.1.2-0.1.dev1_g7fb22a0c2

*2026-09-12 05:11:04*

sglang 0.5.18 on Kunlunxin P800 (XRE 5.37.1). First image for this backend. The plugin stops deriving the vendor from torch attributes, which labelled every CUDA-alias platform nvidia and left kunlunxin.yaml — its bisected operator blacklist, the silu_and_mul routing, the oot_blacklist — never loaded; adapts the vendor layer to 0.5.18 (the overlap_utils symbol is gone, the KV pool moved off ForwardBatch, and the patch runner now isolates one failure instead of letting it disable the rest); forces the JIT CUDA predicates False, since this device answers capability (8, 6) and a real nvcc therefore compiles sm_86 SASS successfully and fails at the launch with "invalid device function"; and routes attention to torch_native, as the vendor klx_attention_* ops exist only in a vendor-compiled sgl_kernel build we do not ship — the SDPA family is blacklisted so flag_gems does not hijack the native path into the same XPU flash-attention compiler failure. F/T dual-compiler serve verified on Qwen3-4B.
