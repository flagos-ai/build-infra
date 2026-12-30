---
title: "llama.cpp1.2.0-spacemit-spert0.7.2-k3"
description: "在进迭时空 K3 上使用 Docker 和 SPERT 0.7.2，通过 ggml-fl 运行 llama.cpp v1.2.0。"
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

## 前置条件

- **架构：** Linux riscv64
- **芯片型号：** 进迭时空（SpacemiT）K3
- **宿主机驱动：** K3 驱动，支持访问 `/dev/tcm` 和 `/proc/set_ai_thread`
- **宿主机运行库：** SPERT 0.7.2 和 `libspine_tcm.so`
- **容器运行环境：** Docker（已在 Bianbu 4.0.5 上使用 Docker 29.1.3 验证）
- **模型：** 本地 GGUF 文件。以下示例使用 Qwen3-4B Q4_0。

## 镜像内容

### 应用与后端

- **ggml-fl 源码：** `727971cac3935026971862011d4e34900dc59439`（含 SpacemiT 后端插件），比 `v0.1.0rc`（`906bf64`）多 4 个提交。
- **llama.cpp：** `v1.2.0`（b13368，`7b923e60a`），使用单独检出的源码构建。
- **ggml：** `1.3.0`

### 内置工具

容器内可直接运行 `llama-bench`、`llama-completion` 和 `llama-server`。镜像不含 Shell，两个厂商运行库和模型均由宿主机提供。

## 启动

**已发布：** `harbor.baai.ac.cn/flagos-app/llama.cpp1.2.0-spacemit-spert0.7.2-k3:2.3.0-0.1.0`

**镜像清单摘要：** `sha256:b94fcb9b8a08bd4caa3a0e642f4812f88a41d8e285b83c1421fc769d0f8eeed2`

在 Bash 中设置镜像地址。

```bash
IMG=harbor.baai.ac.cn/flagos-app/llama.cpp1.2.0-spacemit-spert0.7.2-k3:2.3.0-0.1.0
```

### 无需工具包——直接使用 docker / podman

以下步骤仅在 Docker 上验证过。请在同一 Bash 会话中设置 `IMG` 和 `MODEL`，并根据宿主机实际情况调整模型和运行库路径。一次只运行一个 SPERT 任务。

```bash
MODEL="$HOME/models/Qwen3-4B-Q4_0.gguf"
docker pull --platform linux/riscv64 "$IMG"
```

#### 配置 K3 设备和挂载选项

SPERT 需要将工作线程调度到 K3 的 AI 核心。在测试主机上，使用 Docker 默认 AppArmor 配置时可以发现设备，但推理预热时会触发 SIGILL。测试通过时使用了 `apparmor=unconfined`，该设置会关闭此容器的 AppArmor 防护。仅在专用主机上经管理员批准后使用。自定义配置尚未验证。

如果宿主机启用了 AppArmor，请向管理员获取允许 SPERT 访问 `/proc/set_ai_thread` 的配置，并在执行以下命令前将 `K3_PROFILE` 设为获批的配置名。若未设置，Docker 将使用默认策略。

```bash
opts=(--rm --pull=never --read-only --tmpfs /tmp
  --cap-drop ALL --security-opt no-new-privileges
  --device /dev/tcm:/dev/tcm:rw
  --mount type=bind,src=/usr/local/lib/libspert.so.1,dst=/opt/libspert.so.1,readonly
  --mount type=bind,src=/lib/libspine_tcm.so,dst=/opt/libspine_tcm.so,readonly
  --mount "type=bind,src=${MODEL:?Set MODEL to the GGUF file},dst=/models/model.gguf,readonly")
if [[ -n ${K3_PROFILE:-} ]]; then
  opts+=(--security-opt "apparmor=$K3_PROFILE")
fi
args=(-m /models/model.gguf -dev FlagOS:SpacemiT:0 -ngl 99 -t 8 -c 2048 -lv 4)
```

#### 检查设备发现

默认命令列出可用设备。请确认列表中包含 `FlagOS:SpacemiT:0`。

```bash
docker run "${opts[@]}" "$IMG"
```

#### 生成文本

```bash
docker run "${opts[@]}" "$IMG" /bin/llama-completion "${args[@]}" \
  -no-cnv --temp 0 -n 32 -p 'Write one sentence about the moon.'
```

使用 Qwen3-4B Q4_0 时，请确认日志显示已将 37/37 层卸载到设备，且命令成功生成文本。若预热失败，请先排查问题，再启动服务。

#### 启动单槽位 HTTP 服务

```bash
docker run "${opts[@]}" -p 127.0.0.1:18080:8080 "$IMG" \
  /bin/llama-server "${args[@]}" -np 1 --host 0.0.0.0 --port 8080
```

端口仅绑定到 K3 宿主机的回环地址。在同一主机上另开终端，等待健康检查接口返回 `{"status":"ok"}` 后再发送推理请求。

```bash
curl -fsS http://127.0.0.1:18080/health
curl -fsS http://127.0.0.1:18080/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"qwen3-4b","messages":[{"role":"user","content":"Write one sentence about the moon."}],"max_tokens":32,"temperature":0}'
```

确认请求成功，且响应中的 `choices` 数组非空。

## 更新日志

### 2.3.0-0.1.0

*2026-12-25 07:02:43 UTC*

按应用镜像命名规范重新发布 SpacemiT K3 镜像，镜像清单摘要和镜像内容保持不变。
