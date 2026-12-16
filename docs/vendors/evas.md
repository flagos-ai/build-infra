# evas（EVAS）

backend key：`evas-e200-0.2.6.65`。芯片 E200（TPU），SDK 叫 epoch/hgss。
python 3.10（`cp310` wheel），torch 是 `torch_lpu` 的 CPU 构建 + LPU 设备，
`torch.cuda.is_available()` 为假。

## 平台与设备

- 设备枚举命令 `ev-smi`；一节点 4 卡，每卡一个 `/dev/ev<N>`，另有 `/dev/ev_ctrl`。
- 一个 index 就是一张卡（不是 die）。
- 设备节点必须逐个列出：`run.vendors.evas` 的 raw 档逐个点名 4 张卡加控制节点。
  厂商另有 CDI 路线（生成 spec 后 `--device evas.ai/device=device`），但它要求
  docker ≥ 25，而 evas 构建节点是 20.10.8，所以不走。

## 容器内环境

- 厂商 env（`set_env_hgss.sh`：`PATH` / `LD_LIBRARY_PATH` / `RISCV_HGSS` /
  `VISA_PATH`）同时写进 `/etc/profile.d/vendor.sh` 和镜像 `ENV`。只写前者时
  `docker exec <c> sh -c ...` 什么都看不到（profile.d 只对 login shell 生效，
  BASH_ENV 不覆盖 dash）。
- 构建期必须在 bash 里 source：脚本用 `BASH_SOURCE[0]` 推导自己的根目录。
- SDK 装在 `/opt/evas`。厂商的发布目录名（68 个字符）不是接口，可以不要。
- `EVAS_SDK_ROOT=/opt/evas` 是**镜像级** ENV，FlagTree 的 evas 后端要求它
  （`triton/backends/evas/utils.py` 的 `get_sdk_root()`）。
- `GLIBC_TUNABLES=glibc.rtld.optional_static_tls=0x40000` 是**镜像级** ENV：
  `libzop.so.0` 需要的可选静态 TLS 超出 glibc 2.39 的默认预留，不设置时
  `import torch_lpu` 直接失败。
- `libuuid` 1.0.3 以 deb 内置：`libethrt.so` 的 `libuuid.so.1` 依赖比发行版的高。

## 供应商工具链

- **编译器用 FlagTree**：`flagtree==0.8.0+evas3.6` 发布在
  `flagos-pypi-evas` 上，evas 后端自带 Triton 3.6。厂商没有自己的 Triton；
  upstream 的 `triton==3.6.0` backend 只有 amd/nvidia，对 LPU 完全无用。
  wheel 由 `packaging/flagtree/evas` 构建（`flagtree-builder.yml` 发布 builder
  阶段，`flagtree-wheel.yml` 出 wheel），daily 线从 FlagTree `main` 重建；
  RC 线走 `release/v0.8.0-triton3.6`（`+evas3.6`），3.7 分支没有
  `third_party/evas`。
- `torch_lpu` 引用 `packaging` 却没有声明（`lpu/streams.py`），但 `flag_gems`
  自己声明了 `packaging>=26.0`，所以 runtime 里本来就有。
- `torchvision==0.26.0+cpu` / `torchaudio==2.11.0+cpu` 与 torch 2.11 配套，
  随 deps 一起装。
- **`flag_gems` 5.4.0 在本平台 import 即失败**：没有 `_evas` backend 目录、
  没有 `evas`/`lpu` extra，`DeviceDetector` 走遍所有厂商的设备探测命令都匹配不上，
  抛 `No device were detected`。5.5.0rc2 起有 `_evas`，设备探测也认（`evas` →
  `torch.lpu`），但它 import 时硬依赖 FlagTree 的 EVAS 后端
  （`_evas/utils/readonly_data.py`: `from triton.backends.evas.eager import …`），
  所以镜像必须同时装 FlagTree —— 这也是上面那条 compiler 声明的原因。
  `flag_gems` 走 daily 线的 `5.6.0.dev<date>`（见 `flagos-pypi-daily`），
  因为 evas 的代码只进了 FlagGems `main`，还没进 release 分支。
- **`torch_xla` 不装**：`_XLAC*.so: undefined symbol
  c10::TensorImpl::is_non_overlapping_and_dense_custom()` —— 该 wheel 按未改名的
  旧符号构建，torch 2.11 的 `libc10.so` 只导出 `sym_` 前缀版本。厂商自己的
  Dockerfile 也只 `pip list` 过它，从未 import。
- **`epu` 装它是为了工具，不是为了 import**：`site-packages/jax_plugins/epu/`
  下的 `fc-opt`（204 MB）与 `fc-translate`（57 MB）是离线 MLIR 工具，验收就是
  这两个文件在位且可执行；它的 Python 入口 import `torch_xla`，装不到也无需装。

## 指针

- flags 原文：`.github/build-config.yml` `run.vendors.evas`
- 镜像未发布 / 未验证前一切以 `docs/status-matrix.md` 为准
