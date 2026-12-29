## 前置条件

- **架构:** x86_64
- **芯片型号:** BI-V150
- **宿主机驱动:** 5.0.0
- **模型:** Qwen3.6-35B-A3B，示例使用 4 张卡。

## 镜像内容

使用四张 BI-V150 卡和 FlagCX 运行 Qwen3.6-35B-A3B。

### Python

3.12.11

### 应用软件包

- `sglang==0.5.18`
- `sglang-fl==0.4.0`

### 组件版本

| 组件 | 实装版本 |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0+iluvatar3.6` |
| FlagCX | `0.15.0+corex4.5.0` |
| Triton | `3.6.0` |
| PyTorch | `2.10.0+corex.4.5.0.20260629` |
| sglang-iluvatar-compat | `0.5.18.0` |
| ixrt | `1.1.0+corex.4.5.0.20260629` |

## 环境变量

容器使用 CoreX 4.5.0.20260629。测试主机的内核态驱动版本为 5.0.0，镜像兼容脚本选择了 5.0.1 用户态驱动。此示例使用 4 至 7 号卡。

## 启动

**已发布:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-iluvatar-corex4.5.0:2.3.0-0.4.0`

在宿主机上拉取镜像。

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-iluvatar-corex4.5.0:2.3.0-0.4.0
docker pull "$IMG"
```

### 使用 Docker 启动四卡容器

将 `MODEL_DIR` 改为宿主机上存放 Qwen3.6-35B-A3B 的绝对路径。在同一终端运行以下命令，模型将挂载到容器内的 `/model`。

```bash
MODEL_DIR=/path/to/model
docker run --rm -it --init \
  --network host --ipc host --shm-size 64g \
  --runtime=runc --privileged \
  -v /dev:/dev -v /lib/modules:/lib/modules \
  -v "$MODEL_DIR:/model:ro" "$IMG" bash
```

在容器内启动服务，使用 `TP=4`。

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

## 验证

服务就绪后，在宿主机另开终端执行以下命令。

```bash
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/models
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model": "Qwen3.6-35B-A3B", "messages": [{"role": "user", "content": "What is 17 + 25?"}], "max_tokens": 2048}'
```

确认模型列表包含 `Qwen3.6-35B-A3B`，且第二个请求的 `choices[0].message.content` 返回正确结果 `42`。

## 使用限制

此命令以特权模式挂载宿主机设备和内核模块目录。仅在经授权的隔离主机上运行。
