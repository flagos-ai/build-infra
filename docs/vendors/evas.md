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
- `GLIBC_TUNABLES=glibc.rtld.optional_static_tls=0x40000` 是**镜像级** ENV：
  `libzop.so.0` 需要的可选静态 TLS 超出 glibc 2.39 的默认预留，不设置时
  `import torch_lpu` 直接失败。
- `libuuid` 1.0.3 以 deb 内置：`libethrt.so` 的 `libuuid.so.1` 依赖比发行版的高。

## 供应商工具链

- **没有 FlagTree，也没有厂商 Triton**：索引上的 `triton==3.6.0` 是原样的上游
  wheel，backend 只有 amd/nvidia，对 LPU 完全无用。设备代码走 `torch_lpu`，
  triton 只是 T 路径占位。
- `torch_lpu` 引用 `packaging` 却没有声明（`lpu/streams.py`），是 runtime 的显式依赖。
- **`flag_gems` 5.4.0 在本平台 import 即失败**：没有 `_evas` backend 目录、
  没有 `evas`/`lpu` extra，`DeviceDetector` 走遍所有厂商的设备探测命令都匹配不上，
  抛 `No device were detected`。这不是 env 能绕过的（`GEMS_VENDOR` 会去 import
  不存在的 `_evas`）。5.5.0rc2 同样没有。
- **`torch_xla` 与依赖它的 `epu` 在 torch 2.11 上加载失败**：
  `_XLAC*.so: undefined symbol c10::TensorImpl::is_non_overlapping_and_dense_custom()`
  —— 该 wheel 按未改名的旧符号构建，torch 2.11 的 `libc10.so` 只导出 `sym_` 前缀版本。
  厂商自己的 Dockerfile 也只 `pip list` 过它，从未 import。

## 指针

- flags 原文：`.github/build-config.yml` `run.vendors.evas`
- 镜像未发布 / 未验证前一切以 `docs/status-matrix.md` 为准
