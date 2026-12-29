## 前置条件

- **架构:** x86_64
- **芯片型号:** 海光 BW1101
- **宿主机驱动:** 6.4.2-V2.1.0
- **容器工具包:** DTK 26.04
- **模型:** Qwen3.6-35B-A3B，示例使用 2 张卡。

## 镜像内容

在两张海光 BW1101 上运行 Qwen3.6-35B-A3B，预填充采用 Eager 模式，解码使用图模式。

### Python

3.10.20

### 应用软件包

- `sglang==0.5.18+flagos.hcu1`
- `sglang-fl==0.4.0`

### 组件版本

| 组件 | 实装版本 |
| --- | --- |
| FlagGems | `5.5.0` |
| FlagTree | `0.8.0+hcu3.6` |
| FlagCX | `0.14.1+dtk2604` |
| Triton | `3.6.0` |
| PyTorch | `2.10.0+das.opt1.dtk2604.2608131652.g28498c` |
| torchvision | `0.25.0+das185.dtk2604.torch2100.2608130858.gdcd044` |
| sglang-kernel | `0.4.2.post2+das.dtk2604.torch2100.2607100943.gd00664` |

此镜像保留基础镜像自带的 FlagCX 0.14.1+dtk2604。

## 环境变量

此示例使用 RCCL 进行多卡通信，启动时选择的后端名为 `nccl`。无需另行安装 FlagCX。

## 启动

**已发布:** `harbor.baai.ac.cn/flagos-app/sglang0.5.18-hygon-dtk26.04:2.3.0-0.4.0`

在宿主机上拉取镜像。

```bash
IMG=harbor.baai.ac.cn/flagos-app/sglang0.5.18-hygon-dtk26.04:2.3.0-0.4.0
docker pull "$IMG"
```

### 使用 Docker 启动双卡服务

将 `MODEL_DIR` 改为宿主机上存放 Qwen3.6-35B-A3B 的绝对路径。在同一终端运行以下命令，模型将挂载到容器内的 `/model`。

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

在容器内启动服务，使用 `TP=2`。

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

在同一组 15 道 Math500 题中，默认思考模式答对 10 题，5 题达到 16384 个输出 token 的上限。仅在精度评测请求中设置 `chat_template_kwargs.enable_thinking=false` 后，15 题全部答对，无截断。两次评测的并发数均为 8，服务启动参数相同。
