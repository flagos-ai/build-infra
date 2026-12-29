## 前置条件

- **架构:** x86_64
- **芯片型号:** P800
- **宿主机驱动:** 5.37.1.0
- **模型:** Qwen3.6-27B，示例使用 4 张卡。

## 镜像内容

在四张 P800 卡上使用 MRoPE 参考实现运行 Qwen3.6-27B。

### Python

3.10.12

### 应用软件包

- `sglang==0.5.18`
- `sglang-fl==0.4.0`

### 组件版本

| 组件 | 实装版本 |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0+xpu3.6` |
| FlagCX | `0.0.0+g9e42db3`（沿用基础镜像版本） |
| Triton | `3.6.0` |
| PyTorch | `2.9.0` |
| sglang-kernel | `0.4.2.post2+d4466f4499` |

## 环境变量

使用 XPU-RT 5.37.1 的测试主机有八张 P800 卡。将 XPU_VISIBLE_DEVICES 和 CUDA_VISIBLE_DEVICES 设为相同的四个卡号。为规避默认 MRoPE 路径下出现的空答，示例使用 mrotary_embedding=reference。SGLANG_FL_PER_OP 会替换整组配置，请保留全部六项。

## 启动

**已发布:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-kunlunxin-xre5.37.1:2.3.0-0.4.0`

在宿主机上拉取镜像。

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-kunlunxin-xre5.37.1:2.3.0-0.4.0
docker pull "$IMG"
```

### 使用 Docker 启动四卡服务

将 `MODEL_DIR` 改为宿主机上存放 Qwen3.6-27B 的绝对路径。在同一终端运行以下命令，模型将挂载到容器内的 `/model`。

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

在容器内启动服务，使用 `TP=4`。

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

## 验证

服务就绪后，在宿主机另开终端执行以下命令。

```bash
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/models
curl -fsS --noproxy 127.0.0.1 http://127.0.0.1:30000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model": "Qwen3.6-27B", "messages": [{"role": "user", "content": "What is 17 + 25?"}], "max_tokens": 2048}'
```

确认模型列表包含 `Qwen3.6-27B`，且第二个请求的 `choices[0].message.content` 返回正确结果 `42`。

## 使用限制

此命令以特权模式运行容器并映射八张卡，服务端仅使用 4 至 7 号卡。请在经授权的隔离主机上运行。长推理可能出现重复或没有最终答案。评测同一组 8 道 GPQA 题时，默认思考模式答对 6 题，另有 1 题达到输出上限仍无正文。仅在评测请求中设置 `"chat_template_kwargs": {"enable_thinking": false}` 后，8 题全部正确且正常结束。
