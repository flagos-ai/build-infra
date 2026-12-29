## Prerequisites

- **Architecture:** x86_64
- **Chip models:** BI-V150
- **Host driver:** 5.0.0
- **Model:** Qwen3.6-35B-A3B. This example uses 4 devices.

## Image contents

Serve Qwen3.6-35B-A3B on four BI-V150 devices using FlagCX.

### Python

3.12.11

### Application package

- `sglang==0.5.18`
- `sglang-fl==0.4.0`

### Component versions

| Component | Installed version |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0+iluvatar3.6` |
| FlagCX | `0.15.0+corex4.5.0` |
| Triton | `3.6.0` |
| PyTorch | `2.10.0+corex.4.5.0.20260629` |
| sglang-iluvatar-compat | `0.5.18.0` |
| ixrt | `1.1.0+corex.4.5.0.20260629` |

## Environment

The container uses CoreX 4.5.0.20260629. On the test host, the image selected user-mode driver 5.0.1 for kernel-mode driver 5.0.0. This example uses devices 4 through 7.

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-iluvatar-corex4.5.0:2.3.0-0.4.0`

Pull the image on the host.

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-iluvatar-corex4.5.0:2.3.0-0.4.0
docker pull "$IMG"
```

### Using Docker with four devices

Set `MODEL_DIR` to the absolute path of the Qwen3.6-35B-A3B directory on the host. In the same terminal, run the following command to mount it at `/model` inside the container.

```bash
MODEL_DIR=/path/to/model
docker run --rm -it --init \
  --network host --ipc host --shm-size 64g \
  --runtime=runc --privileged \
  -v /dev:/dev -v /lib/modules:/lib/modules \
  -v "$MODEL_DIR:/model:ro" "$IMG" bash
```

Start the server in the container with `TP=4`.

```bash
source /opt/corex-compat/select.sh
export SGLANG_PLATFORM=sglang_fl
export SGLANG_PLUGINS=sglang_fl
export USE_FLAGGEMS=1
export SGLANG_SKIP_SGL_KERNEL_VERSION_CHECK=1
export SGLANG_IS_FLASHINFER_AVAILABLE=0
export SGLANG_FL_DIST_BACKEND=flagcx
export NCCL_IB_DISABLE=1
export TORCH_COMPILE_DISABLE=1
export CUDA_VISIBLE_DEVICES=4,5,6,7
python3 -m sglang.launch_server \
  --model-path /model \
  --host 127.0.0.1 \
  --trust-remote-code \
  --context-length 32768 \
  --chunked-prefill-size 4096 \
  --max-running-requests 64 \
  --disable-radix-cache \
  --tp-size 4 \
  --mem-fraction-static 0.8 \
  --dtype bfloat16 \
  --attention-backend triton \
  --sampling-backend pytorch \
  --mm-attention-backend triton_attn \
  --disable-fast-image-processor \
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

This command runs a privileged container and mounts host devices and kernel modules. Run it only on an approved, isolated host.

## Changelog

### 2.3.0-0.4.0

*2026-12-29 05:15:45*

Serve Qwen3.6-35B-A3B on four BI-V150 devices with FlagCX for multi-device communication.

### 2.2.0-0.1.dev1_g201484665

*2026-09-23 11:33:09*

First rebuild since the stack moved to 2.2.0, so the tag leaves 2.1.2. The base and runtime underneath are new for two reasons: the CoreX cmake installer was being handed a flag it silently ignores, leaving every image in the chain with a cmake that cannot run (#1011), and FlagGems moves to the version this stack pins. Same sglang and plugin pins as the 2.1.2 image it replaces.

### 2.1.2-0.1.dev1_g201484665

*2026-09-10 11:59:36*

sglang 0.5.18 on iluvatar CoreX 4.5.0. corex torch is CUDA-alias, so sglang's is_cuda() is true while the platform has neither an NVIDIA device nor the NVIDIA-only packages its CUDA paths expect: the plugin branch closes the four resulting gaps (flashinfer import face via an on-disk stub package, the sm75 dtype floor, the nvcc-JIT clamp_position, and vendor triton 3.2 missing the PDL intrinsics). F/T dual-compiler E2E verified on Qwen3-4B.
