# megatron app 验证文档

megatron-core（Megatron-LM-FL fork）应用镜像（`megatron_training0.17.1` /
`megatron_rl0.17.1`——app 键带版本号）的验证记录，按版本拆目录。

## 入口

| 文档 | 内容 |
|---|---|
| [megatron-verification-matrix.md](megatron-verification-matrix.md) | 验证状态矩阵（场景 × 编译器 × 后端；状态块由 `scripts/render_status_matrix.py` 自动重写，矩阵内外的 wiki 链接为手写 prose） |
| [megatron-0.17.1/index.md](megatron-0.17.1/index.md) | 0.17.1 版验证报告入口：背景、后端索引、版本级结论/遗留 |
| [megatron-0.17.1/playbook.md](megatron-0.17.1/playbook.md) | 标准流程（wheel 构建 + app 镜像 + 节点 verify）与弯路记录 |
| [megatron-0.17.1/decisions.md](megatron-0.17.1/decisions.md) | 自动化边界、风险痛点、ADR |
| [megatron-0.17.1/report-builder.md](megatron-0.17.1/report-builder.md) | wheel 构建报告（`builder/` 产出） |
| [megatron-0.18.2/index.md](megatron-0.18.2/index.md) | 0.18.2 版验证报告入口（与 0.17.1 分开追踪） |
| [transformer-engine-availability.md](transformer-engine-availability.md) | 各后端 `transformer_engine` 的可用性横向对比（厂商版本、cp tag、阻塞点）；不随 megatron 版本变化 |

## 各版本目录结构

```
megatron-0.X.Y/
├── index.md              # 背景 + 后端索引表 + 版本级结论/遗留
├── playbook.md           # 标准流程 + 弯路记录
├── decisions.md          # 自动化边界 + 风险痛点 + ADR
├── report-builder.md     # wheel 构建报告（builder/ 产出）
└── backends/             # 每后端一节验证记录（<vendor>.md）
```

## 其他目录

- `memory/` **已删除**（PR #632）。agent 工作记忆统一放在仓库外的 user memory，
  交付结论并入本目录。
