---
title: "ggml-fl on SpacemiT K3 (native)"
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

Build llama.cpp on a SpacemiT K3 host and use ggml-fl to offload model computation to the K3 AI cores. This example runs Qwen3-4B Q4_0 directly on Linux without a container.

This guide targets [ggml-fl v0.1.0rc](https://github.com/flagos-ai/ggml-fl/tree/v0.1.0rc) for FlagOS 2.3. This tag uses the `ggml-flagos` build target and `libggml-flagos.so` library in the ggml-fl repository.

## Prerequisites

- Host — SpacemiT K3, Linux `riscv64`
- Toolchain — Bash, Git, curl, CMake ≥ 3.18, Ninja, GCC ≥ 15 with SpacemiT IME2 support
- Model — Place the Qwen3-4B Q4_0 GGUF file at `$HOME/models/Qwen3-4B-Q4_0.gguf`

## Set up SPERT 0.7.2

Run the commands in order in a fresh Bash session. If this SDK version is installed under `/usr/local`, set `sp=/usr/local` and skip to the build step.

```bash
sdk=spine-runtime.riscv64.0.7.2.tar.gz
curl -fL "https://github.com/spacemit-com/spine-runtime/releases/download/0.7.2/$sdk" -o "$sdk" &&
echo "00fc10b33a8cd984e2fe4efed8fb7c3b64292e70fabd3ffb4687eaece332af16  $sdk" | sha256sum -c - &&
tar -xzf "$sdk" -C "$HOME" &&
sp="$HOME/spine-runtime.riscv64.0.7.2"
```

## Build the backend and inference tools

The recursive clone includes the pinned llama.cpp submodule (`b13186`).

```bash
git clone --branch v0.1.0rc --recurse-submodules https://github.com/flagos-ai/ggml-fl.git ggml-fl-k3 &&
cd ggml-fl-k3 &&
test -f "$sp/include/spert.hpp" && test -e "$sp/lib/libspert.so" &&
cmake -S . -B build-k3 -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DGGML_FLAGOS_SPACEMIT=ON -DGGML_FLAGOS_ILUVATAR=OFF \
  -DFLAGOS_SPACEMIT_SPERT_DIR="$sp" -DLLAMA_BUILD_UI=OFF &&
cmake --build build-k3 --parallel 8 --target ggml-flagos \
  flagos-provider-spacemit llama-bench llama-completion
```

## Check the device and run inference

```bash
bin="$PWD/build-k3/bin"
export LD_LIBRARY_PATH="$sp/lib:$bin${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export GGML_BACKEND_PATH="$bin/libggml-flagos.so"
"$bin/llama-bench" --list-devices
```

Look for `FlagOS:SpacemiT:0`. If only the CPU appears, check for `libflagos-provider-spacemit.so` in `$bin` and run `ldd "$bin/libflagos-provider-spacemit.so"` to confirm that the loader can resolve `libspert.so`.

```bash
"$bin/llama-completion" -m "$HOME/models/Qwen3-4B-Q4_0.gguf" \
  -dev FlagOS:SpacemiT:0 -ngl 99 -t 8 -c 2048 -no-cnv --temp 0 -n 32 \
  -p "Write one sentence about the moon."
```

Check the loading log for all 37 layers offloaded to K3 and confirm that new text follows the prompt. For operator checks, accuracy comparisons and single-slot serving, see the [K3 testing guide](https://github.com/flagos-ai/ggml-fl/blob/v0.1.0rc/TESTING.md).
