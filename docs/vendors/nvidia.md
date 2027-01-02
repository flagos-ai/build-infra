# nvidia（CUDA）

backend key：`nvidia-cuda13.3` / `nvidia-cuda13.0.3`。
x86_64、python 3.12，
平台 H20（megatron 线另有 H100 记录）。**这是唯一 app 层发布名与 backend 名不同的厂商**：
`…-nvidia-cuda13.3` 对外发成 `…-generic-13.3`（同 tag、同内容），按厂商字符串查找
制品路径会落空。

## cuda12.8 已退役（2026-12-11）

- CUDA 12.8 线 2026-11-05 冻结（torch 2.13 没有 cu128 wheel，cu128 轨道止于 2.11.0），
  2026-12-11 整个后端从 `configs.yaml` 移除。它的 base Containerfile、changelog 与
  configs 行在 `attic/`，已推的镜像与 wheel 仍在 registry / 索引上可拉。
- 结论随后端一起退场：新开 GPU 线走 `add-backend` 流程，不在旧 key 上续。

## cuda13.0.3（2026-11-22 起，仅 base + runtime）

- **为什么另开一条线而不是改 13.3**：vLLM 拉入的第三方依赖里有相当一部分按 CUDA 小版本
  预编译，我们改不了它们。CUDA 的小版本兼容只向前（13.0 上编的能跑在 13.3 上，反之不行），
  所以工具链应当是 wheel 的编译目标（cu130），而不是更新的 13.3。同一条线里 torch 是
  `2.13.0+cu130` 不变 —— 降的是 toolkit，不是 torch。
- **NCCL 与 13.3 相反**：13.3 的 NGC runtime 镜像完全不带 NCCL，必须自己装 `libnccl2`
  并 hold；13.0.3 的**自带并已 hold** `libnccl2 2.28.3-1+cuda13.0`，所以这层对 NCCL
  什么都不做。照 13.3 的写法去装会撞 `Held packages were changed` —— 这个报错就是两条线
  差异的指示。
- **`flagcx` 仍是 `0.14.1+cuda13.3`**：它是唯一携带链接 `libcudart.so.13` 的
  `libflagcx.so` 的 wheel，已在 13.0.3 上验证过 `import torch` / `import flag_gems` 正常。
  它是本线上唯一「为另一条线编的」构建产物；正式化时应在该 base 上用 `packaging/flagcx`
  重编 `+cuda13.0.3`。
- 暂无 `extras:`（归 FlagGems 发布）；app 层尚未声明，状态矩阵里不带这条线。
- 已推送镜像由无 git 的工作树构建，`org.opencontainers.image.revision` 为空，
  `base_image_status.py` 无法做溯源 —— 正式回补时需用带 git 的检出重建一次。

## 平台与设备

- 设备枚举命令 `nvidia-smi`。
- **raw 档只给设备节点不够**：`/dev/nvidia0` + `/dev/nvidiactl` + `/dev/nvidia-uvm`
  之外还要只读挂宿主的三份文件（`nvidia-smi`、`libnvidia-ml.so.1`、`libcuda.so.1`），
  否则容器里既没有 smi 也没有 CUDA。toolkit 档只靠 `--gpus all`，prereq
  `nvidia-container-toolkit`。flags 原文见 `.github/build-config.yml`
  `run.vendors.nvidia`。
- 各条 CUDA 线都是 python 3.12，**同一个 cp312 wheel 可跨 CUDA 版本用**（cu130 构建的
  wheel 在 13.0 线上单步安装即通过）；跨 OS/架构（aarch64）未验。
- cuda13.3 的 torch 闭包：torch 2.13.0+cu130 / torchvision 0.28.0+cu130，**torchaudio
  停在 2.11.0+cu130**（cu130 索引没有更新的 torchaudio，且 2.11.0 的 wheel 不声明任何
  requires-dist，与 torch 版本无关）。T 路径 triton 随之升到 3.7.1（torch 2.13 自己声明
  的版本）；FlagTree 保持 0.7.0，它自带 triton，只影响 T 路径。
- **flagcx 的 ABI 同样锁死 build-time torch**：torch 2.13 去掉了 c10 的
  `materialize_cow_storage`（改为 `materialize_cow`），旧 wheel 的 `_C.so` 留下未定义符号。
  而 `flagcx` 是 torch 的 privateuse1 后端扩展、会被 torch 自动加载，因此**符号不匹配时
  连 `import torch` 都失败**（报 `Failed to load the backend extension: flagcx`，掩盖了
  真正的 undefined symbol）。它的构建环境是 `flagos-dev/flagcx-builder-nvidia-cuda13.3`
  ——该镜像的 torch pin 取自 configs.yaml `deps`，所以 **torch 一升，flags 顺序是
  builder 镜像 → wheel → runtime**（builder 里装的是哪个 torch，编出的 `.so` 就绑哪个）。

## 供应商工具链（会污染其他厂商的结论）

- **NVIDIA triton 驱动的 `is_active()` 用 `ctypes.CDLL("libcuda.so.1")` + `cuInit`
  探活 —— 任何带 CUDA 兼容 stub 的平台都会被误判成 active。** 后果是 vLLM 报
  "2 active driver(s) (expected 1)" 后**整体关掉 Triton**，随后首次 kernel 编译
  死在 `_create_driver`。真实案例是 hygon DTK 26.10（`/opt/dtk-26.10/cuda/...` 下有
  stub）；而且**不先 import torch 的探针会看到 `nvidia False`，已加载的进程看到
  `True`** —— 这是"NVIDIA 的代码证伪另一个厂商的 triton 结论"最常见的路径。
- **cp 绑定随线变化**：0.20.2 的 empty wheel 是 `py3-none-any`（到处可复用），0.24.0
  变成 `cp312-cp312-linux_x86_64` —— 仅仅因为声明了 Rust 扩展（`VLLM_USE_RUST_FRONTEND`
  必须保持默认 0），一个 `.so` 都没编也照样把 wheel 绑到 CPython 小版本。→ 每个 python
  小版本各要一份 wheel。
- **CUDA 13.3 上 `import flag_gems` 会因 flagtree 的 nvidia TLE dlopen `libflagcx.so`
  失败**（它 link 的是 `libcudart.so.12`，CUDA 13 没有），而该异常**绕过**
  `has_triton_tle` 的 ImportError 探针 → `deps` 里必须钉 `flagcx==0.14.0+cuda13.3`
  （用它自己的 `libcudart.so.13`），否则回退到 `triton/_C/libflagcx.so` 就复现。
- **flash-attn 的 ABI 锁死 build-time torch == runtime torch**，故按 torch 打 tag
  （现役 `+fl.cu130.torch213`）；它是 RL 动态引擎的硬依赖。
  **torch 一升就必须重编**：tag 里的 torch 段就是 build-time torch，旧 wheel 的
  `.so` 在新 torch 上 import 即报 undefined symbol。
- **插件源码安装必须 `--no-build-isolation`**：构建隔离会自己下载 `torch>=2.7.1`
  （约 2.4 GB）并**用那个 torch 编插件**，直接破坏镜像里匹配好的版本矩阵。
- flagtree 的 nvidia 后端**没有 `register_cache` 钩子**（metax/sunrise/iluvatar 有），
  LLVM 走 `LLVM_SYSPATH`，因此 **`TRITON_OFFLINE_BUILD` 必须保持未设**（一设就要求
  八个 CUDA toolkit 目录 + 一个含 FlagPrism/flagcx 的离线目录）。`LLVM_SYSPATH`
  无人校验，所以 builder 留 hash 记录、wheel 阶段三方比对。
- 空 wheel 的 `_C.abi3.so: undefined symbol: _ZN3c10…` 是**二进制 wheel 与宿主 CUDA
  ABI 不匹配**，非致命（C 扩展优雅降级），但生产要按匹配的 CUDA 源码构建。
- **cu13 上 TE 最高 2.12.0（不覆盖依赖时）**：TE 2.13.0 起硬引用 cuBLAS 私有符号
  `cublasLtGroupedMatrixLayoutInit_internal` 等，该符号只在 cuBLAS ≥ 13.4 出现；
  cuda13.x 的 venv 自带 `nvidia-cublas 13.1.1.3`，torch 的 DT_RPATH 指向 venv，
  `LD_LIBRARY_PATH` / `LD_PRELOAD` 都赢不过它——唯一有效的覆盖是往 venv 装
  `nvidia-cublas==13.4.0.1`，与 `cuda-toolkit==13.0.3.0` 声明的 `nvidia-cublas==13.1.1.3.*`
  冲突（pip 只警告），代价是整个 cu13 矩阵重建重验。**功能代价低**：megatron-core
  0.18.2 只在三条可选路径上要 TE ≥ 2.13/2.14（`moe_single_grouped_weight`、
  `sqrtsoftplus` 融合打分、CuTeGEMM MXFP8 融合——H20 是 SM90 不触发），默认训练路径
  不触发。版本契约：`transformer_engine_torch` 必须与官方 front-end/core 同为无标签版本
  （TE 有三方版本相等断言），自编 binding 不能带 PEP 440 local label。

## 平台级 kernel / op 地雷

- **零 sgl-kernel / `_Dummy` shim 路线在真 CUDA 上不成立**：CUDA 上 `sgl_kernel` 是默认
  执行路径、有真算子要跑，shim 返回空形状 → 前向崩
  `not enough values to unpack`（qkv 长度 0 / prefill 捕获），CUDA graph 开关都一样。
  这套 shim 在 NPU/PrivateUse1 各厂商成立，**不能搬到 CUDA**。flashinfer 的模块级
  import 里只有 3 处是硬阻塞，其余全被 env/`try-except` 护住。
- **vLLM 0.24.0 的 CUDA 平台无条件 import flashinfer**（`flashinfer_sampler_supported()`
  默认 True）而 runtime 不带 flashinfer → 启动即 import 错。只需 env
  `VLLM_USE_FLASHINFER_SAMPLER=0`。
- **flagtree 路径上硬编码的 `@torch.compile` + torch 2.10 的 inductor 子进程 worker 池
  会崩** `Cannot re-initialize CUDA in forked subprocess`（fork 出的 worker 里调
  `torch.cuda.current_device()`）。规避 `TORCHINDUCTOR_COMPILE_THREADS=1`（强制内联）。
  与其他厂商不同，nvidia 线**没有 jit 补丁前置**，`--disable-jit-fuser` 直接够用。
- **历史更正**：曾把 `opencv-python-headless` 的 `numpy>=2` 当成与 flag_gems
  `numpy==1.26.4` 的真冲突并全局 bump —— 那是**伪冲突**（wheel 编于 2.x 但运行时向后
  兼容 1.x）。真实约束只有 python 版本上限与厂商 torch ABI 两条。

## 设备状态危险

- 本项目内**没有 nvidia 特有的设备占用/毒化记录**。通用的残留容器清理纪律见
  `node-ops` 技能，不在此重复。
- 已知构建期缺口：**cuda13.3 的 runtime 没有 psutil**，声明 psutil 的包单步安装会失败，
  需先走公共镜像预装。

## 指针

- 逐后端记录：`packaging/{vllm,sglang,megatron}/docs/*/backends/nvidia.md`
- 编译链与 repack 口径：`packaging/vllm/docs/vllm-0.24.0/playbook.md`
- 编译器构建事实：`packaging/flagtree/README.md`（nvidia builder 段）
- NVIDIA 驱动 `is_active()` 误认他厂商设备的机制（症状、复现、DTK CUDA stub 的角色，
  以及 hygon wheel 里已落地的改法）：`packaging/vllm/docs/handoffs/hygon-triton-3.7.0-dtk2610-defects.md`
