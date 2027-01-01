# packaging/ — 应用镜像打包资料

`packaging/` 下四个应用（vllm / megatron / sglang / verl）的镜像打包资料
收敛到同一骨架。本文件是目录结构约定与引用维护清单——**移动文件必须同步
文末清单所列引用点**。

## 目标骨架

```
packaging/<app>/                          # app = vllm | sglang | megatron | verl
├── config.yaml                           # repack 分类规则（仅 repack 型：vllm、sglang）
├── build-and-repack.sh                   # wheel 构建（vllm、sglang）
├── build-sdist.sh / merge-runtime-base.py   # sglang 特有（sdist 构建链）
├── builder/                              # fork 源码 wheel 构建设施（megatron；verl 未来同款）
├── verify/verify-<app>-backend.sh        # 节点验证脚本（统一 verify/ 子目录）
├── status_matrix.<appkey>.yaml           # 矩阵数据源（docs/status-matrix.md 既有约定）
├── wheels/                               # 构建产物（*.whl，gitignore）
└── docs/
    ├── README.md                         # 入口索引（每个 app 必须有）
    ├── <app>-verification-matrix.md      # 矩阵渲染目标（render_status_matrix.py 既有约定）
    ├── handoffs/                         # vendor 交接报告（vllm 已有）
    └── <app>-<version>/                  # 每版本验证报告
        ├── index.md                      # 背景 + 后端索引 + 版本级结论/遗留
        ├── playbook.md                   # 标准流程 + 弯路记录
        ├── decisions.md                  # 自动化边界 + 风险痛点 + ADR
        └── backends/<vendor>.md          # 每后端验证记录
```

## 命名规则

- **文档目录 `<app>-<version>` 带连字符**：`vllm-0.24.0`、`megatron-0.17.1`。
- **app 键 `<app><version>` 不带连字符**：`vllm0.24.0`、`megatron_training0.17.1`
  / `megatron_rl0.17.1` —— 是 workflow 输入、Harbor repo 段、status_matrix 文件名的
  唯一事实源，**保持现状不改**（megatron 两条线 2026-09-23 起同样带版本号）。
- **状态矩阵**：`status_matrix.<appkey>.yaml` 是数据源（人工只改 YAML），
  `docs/<app>-verification-matrix.md` 是渲染目标——marker 块由
  `scripts/render_status_matrix.py` 重写，marker 外的手写 prose（含 wiki
  链接）保留。新增组件时在渲染脚本 COMPONENTS 注册。

## 各 app 变体

| app | 打包模型 | 特有文件 | 现状 |
|---|---|---|---|
| vllm | repack（empty 构建 + `+flagos` + 单步安装） | `config.yaml` + `build-and-repack.sh` | vllm-0.24.0 / vllm-0.32.0 已按 per-version 布局 |
| sglang | repack + sdist | 同 vllm + `build-sdist.sh` + `merge-runtime-base.py` | 0.5.18 per-vendor wheel 打包验证中 |
| megatron | fork 源码 wheel（`0.17.1+fl.<date>.g<sha>`） | `builder/` | megatron-0.17.1 已按 per-version 布局 |
| verl | fork 源码 wheel（规划中） | `builder/`（未来） | 实施计划已确认，验证设施未落位 |

`packaging/flagtree/`、`packaging/flaggems/`、`packaging/flash-attn/` 是
runtime 层/编译器 wheel（非四 app，不适用本骨架）；`packaging/script/` 是
共享工具（`repack.py` / `audit-deps.py`），不属任何 app——工具职责、
repack 链与 wheel tag 的判定见 `packaging/script/README.md`。
`packaging/flagcx/` 同样不适用本骨架——它有三条通道（deb / wheel / builder），
产物都不是应用镜像，入口是 `packaging/flagcx/README.md`，设计档是
`packaging/flagcx/DESIGN.md`（deb）与 `WHEEL-DESIGN.md`（wheel + builder），
CI 在 `.github/workflows/flagcx-{deb,wheel,builder}.yml`。
`packaging/flaglibs/` 也不适用本骨架——它是 7 个纯 Python 算子库
（FlagAttention/FlagSparse/FlagBLAS/FlagAudio/FlagFFT/FlagGems-vllm/FlagGems-sglang）的
vendor 无关 wheel 发布线，入口是 `packaging/flaglibs/README.md`，CI 在
`.github/workflows/flaglibs-wheel.yml`。
`packaging/flagos-compressor/` 同理——单包纯 Python wheel（flagos-compressor，
无 C 扩展），构建脚本 `build.sh`，CI 在 `.github/workflows/flagos-compressor-wheel.yml`。
`packaging/flaggems-vllm/` 是 FlagGems-vllm 的 daily 与 RC 两条行（与
`packaging/flaggems/` 同形，区别只在版本规则——上游没有 setuptools_scm），
CI 在 `.github/workflows/flaggems-vllm-wheel.yml`；它的 release 行仍在
`packaging/flaglibs/`。
`packaging/torch-fl/` 是 Torch-FL 设备插件 wheel 线——backend-specific，
每个平台一只、只进各自 vendor 索引；构建环境用 Torch-FL 自己 CI 的镜像
（其构建 pin torch 2.10），入口是 `packaging/torch-fl/README.md`，CI 在
`.github/workflows/torch-fl-wheel.yml`。
`packaging/transformer-engine/` 是 TransformerEngine-FL 派发层纯 Python wheel 线
（`py3-none-any`，全后端共用一只，NVIDIA 也是通道），入口是
`packaging/transformer-engine/README.md`，设计档是
`packaging/transformer-engine/DESIGN.md`，由通用发布 workflow
`.github/workflows/wheel-release.yml`（`--package transformer_engine`）驱动。
`packaging/packages.yaml` 是全部对外分发软件包（wheel / deb / rpm / 源码）的包目录；
wheel 由发布步骤自动记录、review-gated PR 落地，数据模型、链接拼接与记录机制见 `docs/wheel-info.md`。

## 引用维护清单

移动或重命名下列文件时，必须同步所有引用点：

| 文件 | 引用点 |
|---|---|
| `verify/verify-<app>-backend.sh` | `.github/workflows/<app>-app-image.yml`（调用行 + 注释）；`scripts/verify_collect_cells.py`（`APP_VERIFY` script 字段）；`docs/verify-orchestrator.md`；app 内 playbook/decisions |
| `status_matrix.<appkey>.yaml` | `scripts/render_status_matrix.py`（COMPONENTS 注册）；`docs/status-matrix.md` |
| `docs/<app>-<version>/` 内文件 | 同目录互链（wiki 链接 `[[...]]` 或相对路径）；其他 app 文档 |

## 未来落点

- **sglang**：`verify/verify-sglang-backend.sh`、`status_matrix.sglang0.5.18.yaml`
  待验证设施展开时落位（骨架位置已预留）。
- **verl**：`verify/verify-verl-backend.sh`、`status_matrix.verl0.7.0.yaml`、
  `builder/` 待实施计划落地。
- 验证设施按本骨架落位后，更新「各 app 变体」表。
