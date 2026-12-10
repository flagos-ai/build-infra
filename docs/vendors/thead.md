# thead（平头哥）

backend key：`thead-ppu2.1.0`（T-Head ZW810E），PPU 2.1.0 SDK 线；
`thead-ppu2.2.1` 是同设备的 PPU 2.2.1 线。

> **适用平台：阿里云 PAI-DSW。** base 直接 `FROM` 平头哥的 PAI-DSW 训练镜像，
> runtime 叠在其上，整条线在 PAI-DSW 环境里构建+验证——base/runtime 的镜像描述里
> 也标了「适用平台」一行。本质上可移植到物理机；迁移裸机前按惯例先实测设备可见性与
> SDK 行为即可。

## base 镜像是「直接引用」，不是安装

平头哥不出 SDK 安装包，也不在 filestore 上放 SDK 源码 —— PPU SDK 只存在于其
PAI-DSW 训练镜像里。因此 `base/thead-ppu2.1.0` 直接 `FROM` 该镜像
（`youyu-registry.cn-wulanchabu.cr.aliyuncs.com/train/torch:pai-dsw`，~25 GB，
PPU_SDK v2.1.0 位于 `/usr/local/PPU_SDK`），只做三件事：摘掉 PAI 平台
entrypoint（`/home/pai/bin/entrypoint`）、把 pip 索引指回栈镜像站、补
cmake + libpython3-dev。

镜像内**不含 torch/triton**，Python 栈全部由 runtime 的 venv 承担 —— 与其他
后端同形。所以「base 镜像需要与 PAI 团队协作」这一外部依赖已经不存在了：
要换 SDK 版本时，换的只是那条 `FROM`。

## 构建走 image workflow（runner 注册在 org 层）

`thead-ppu2.1.0` 的 `[self-hosted, thead]` runner 注册在 flagos-ai **组织层面**
（与 `ascend-cann9.2.1` 同理），不出现在本仓库的 runner 列表里，但标签能正常
路由到它。base / runtime 走常规 image workflow（`base-image.yml` /
`runtime-image.yml`）跑在这台 runner 上。

这台 runner 就是那台阿里云 PAI-DSW 节点本身，因此能拉只在阿里云境内可达的
~25 GB 厂商镜像 —— GitHub 托管 runner 做不到，这也是本层不可省的原因。

节点是临时虚拟机，持久盘 `/mnt/cpfs/flagos-thead/`（CPFS，685 GB）与 OSS 挂载
（`/mnt/data`、`/mnt/data1`，512 TB）可写，适合放大归档。

## 依赖链上的外部站点

torch / triton 的真 wheel 已上传到 `flagos-pypi-thead`，configs 按版本名引用。
真 wheel 源在 `pkg.flytiger-eco.com`，按「所有 wheel 先进厂商索引、不直连厂商
URL」的规矩转存到索引：

| 包 | 版本 |
|---|---|
| torch | `2.10.0+v0.1.0.ppu2.1.1` |
| triton | `3.6.0+v0.2.0.ppu2.1.1` |
| torchvision | `0.25.0+v0.1.0.ppu2.1.1` |
| torchaudio | `2.10.0+v0.1.0.ppu2.1.1` |

triton 早先转存的是 `3.5.0+v0.2.0.ppu2.1.1`，与 FlagTree 0.7.0+ppu3.6 自带的
3.6.0 不同版本；2026-12-10 换成 3.6.0，两者对齐。

torchvision / torchaudio 从厂商的 `pypi_generic` 目录取真 wheel（`pypi_index`
上的 5 KB `setup.py` 只是按平台回拉真 wheel 的存根）。两者带编译扩展，
转存时保留厂商的 `cp312-cp312-linux_x86_64` 文件名与平台标签；torch 当初被
改名为 `py3-none-any` 是厂商自己的打包选择，不要套用到这两个上。

## transformer_engine：厂商包 + 我们的 metadata 补丁

SDK 2.2.1 上 TE 只有厂商预编译包可用（官方源码编译会撞 #2028 / #2029），而我们索引上那
一份是 repack，metadata 被改过。三个前提条件先记清楚：

- **厂商 `pypi_index` 里的 `transformer_engine-*.tar.gz` 不是源码**，是 7 KB 的选择器：
  它读 `pypi_generic/transformer_engine/index.json`，按 (python, os, cuda, torch, sdk)
  回拉真 wheel。所以从厂商源装必须 `--no-build-isolation`——隔离环境里没有 torch，
  选择器直接报 `Import torch failed`。
- **要 `2.16+v0.1.0.ppu2.2.0`，不是 `ppu2.2.1`**：torch 2.13.0 对应的条目建于 SDK
  2.2.0，靠 `"2.2.0": {"supported": ["2.2.1"]}` 声明可用于 2.2.1。请求 `ppu2.2.1` 会
  命中 `setup.py` 的防呆分支（`python_requires=">9.9"`），报一个与真实原因无关的
  `requires a different Python`。
- **选择器硬编码 `USE_MANYLINUX = True`**，OS 键永远是 `alios7u2`；索引里
  `ubuntu2404` 的条目从 pip 这条路走不到，读它的报错时要记得这一点。

repack 的改动只有两处，都在 `.dist-info/METADATA`，`RECORD` 重算后重新打包：

| 改动 | 原因 |
|---|---|
| 新增 `Requires-Dist: ml-dtypes>=0.5.4,<0.6` | `onnx` / `onnx-ir` / `onnxscript` 对 ml-dtypes 只有下限，会解到 0.6/0.7，而这两个版本都要求 `numpy>=2.0.0`，把 runtime 的 `1.26.4` 顶掉。0.5.4 是 py3.12 上仍接受 `numpy>=1.26` 的最后一版 |
| `Metadata-Version: 2.1 → 2.2` | 厂商包带 `Dynamic:` 字段，metadata 2.1 下非法，twine 拒收（`dynamic introduced in metadata version 2.2`） |

产物在 `flagos-pypi-thead`，文件名与版本沿用厂商原名。这是厂商的正式版本包、只是换了
分发渠道，**不进 `packages.yaml`**（那里记我们自己构建发布的制品）。

复现（构建步，只产出这一个 wheel；`--no-deps` 的作用是别让 pip 顺带构建 torch 等依赖，
依赖不参与 repack，安装时照常从索引解析）：

```bash
pip wheel --no-build-isolation --no-deps \
  "transformer_engine==2.16+v0.1.0.ppu2.2.0" -w /tmp/te
```

再改上述两行 → 重算 `RECORD` → 重新打包。

设备侧的事实一并记在这里，免得再从 issue 里翻：TE 的 FP8 要 compute capability ≥ 8.9、
mxfp8 要 ≥ 10.0，而 ZW810E 报 `(8, 0)`，所以 FP8/mxfp8 在这台设备上不可用（与构建方式
无关）；cuDNN 依赖的 fused 算子另需 `nvidia-cudnn-frontend>=1.23`，缺了就静默跳过。
bf16/fp16 正常。

## 指针

- `configs.yaml` `vendors.thead.ppu2.1.0`
- `base/thead-ppu2.1.0`、`base/changelogs/thead-ppu2.1.0.yaml`
- `.github/build-config.yml`：runner 标签、`run.vendors.thead`（无 toolkit，
  `-v /dev:/dev`）、`verify.vendors.thead`（`ppu-smi`）
- `.github/build-config.yml` `runners`：`thead-ppu2.1.0` 的 `alias` 为 `thead`
