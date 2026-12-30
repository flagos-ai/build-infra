---
title: "llama.cpp1.2.0-spacemit-spert0.7.2-k3"
description: "Run llama.cpp v1.2.0 with ggml-fl on SpacemiT K3 using Docker and SPERT 0.7.2."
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

- **Architecture:** Linux riscv64
- **Chip model:** SpacemiT K3
- **Host driver:** K3 driver with access to `/dev/tcm` and `/proc/set_ai_thread`
- **Host libraries:** SPERT 0.7.2 and `libspine_tcm.so`
- **Container runtime:** Docker (tested with 29.1.3 on Bianbu 4.0.5)
- **Model:** A local GGUF file. The examples use Qwen3-4B Q4_0.

## Image contents

### Application

- **ggml-fl source:** `727971cac3935026971862011d4e34900dc59439` (SpacemiT provider), four commits after `v0.1.0rc` (`906bf64`).
- **llama.cpp:** `v1.2.0` (b13368, `7b923e60a`), built from a separate source checkout
- **ggml:** `1.3.0`

### Included tools

`llama-bench`, `llama-completion` and `llama-server` run directly in the container. The image has no shell. The host supplies both vendor libraries and the model.

## Launch

**Published:** `harbor.baai.ac.cn/flagos-app/llama.cpp1.2.0-spacemit-spert0.7.2-k3:2.3.0-0.1.0`

**Manifest digest:** `sha256:b94fcb9b8a08bd4caa3a0e642f4812f88a41d8e285b83c1421fc769d0f8eeed2`

Set the image reference in Bash.

```bash
IMG=harbor.baai.ac.cn/flagos-app/llama.cpp1.2.0-spacemit-spert0.7.2-k3:2.3.0-0.1.0
```

### Without a toolkit — plain docker / podman

Only Docker has been tested on K3. Set `IMG` and `MODEL` in the same Bash session. Adjust the model and library paths to match your host. Run one SPERT workload at a time.

```bash
MODEL="$HOME/models/Qwen3-4B-Q4_0.gguf"
docker pull --platform linux/riscv64 "$IMG"
```

#### Prepare the K3 device and mounts

SPERT needs permission to place workers on K3 AI cores. On the tested host, Docker's default AppArmor profile allowed device discovery but generation failed during warmup with SIGILL. The successful test used `apparmor=unconfined`, which disables AppArmor confinement for that container. Use this setting only with operator approval on a dedicated host. No custom profile has been verified.

On hosts with AppArmor, ask the host administrator for a profile that permits SPERT access to `/proc/set_ai_thread`. Set `K3_PROFILE` to the approved profile before preparing the options. If unset, Docker uses its default policy.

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

#### Check device discovery

The default command lists devices. Look for `FlagOS:SpacemiT:0`.

```bash
docker run "${opts[@]}" "$IMG"
```

#### Generate text

```bash
docker run "${opts[@]}" "$IMG" /bin/llama-completion "${args[@]}" \
  -no-cnv --temp 0 -n 32 -p 'Write one sentence about the moon.'
```

For Qwen3-4B Q4_0, check that the log reports 37/37 layers offloaded to the device and that the command generates text. Stop here if warmup fails.

#### Start a single-slot HTTP server

```bash
docker run "${opts[@]}" -p 127.0.0.1:18080:8080 "$IMG" \
  /bin/llama-server "${args[@]}" -np 1 --host 0.0.0.0 --port 8080
```

The published port is bound to the K3 host’s loopback interface. In another terminal on the same host, wait for the health endpoint to return `{"status":"ok"}` before sending a request.

```bash
curl -fsS http://127.0.0.1:18080/health
curl -fsS http://127.0.0.1:18080/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"qwen3-4b","messages":[{"role":"user","content":"Write one sentence about the moon."}],"max_tokens":32,"temperature":0}'
```

Check for a successful response with a nonempty `choices` array.

## Changelog

### 2.3.0-0.1.0

*2026-12-25 07:02:43 UTC*

Republished the SpacemiT K3 image under the application naming convention. The manifest digest and image contents are unchanged.
