---
name: refresh-runtime-images
description: Rebuild and push runtime images. Trigger on 刷新运行时镜像 / rebuild runtime images / refresh runtime.
---

# 刷新 runtime 镜像

## 顺序固定，三步

1. 先写 changelog：每个 backend 在 `runtime/changelogs/<backend>.yaml` 的
   `entries:` 最上面加一条待定条目（`date` 留空，`reason` + `reason_zh` 都写）。
   一条 entry = 5 行。批量加完检查每个文件只加了 5 行。提 PR，等合并。
2. 合并后派发：

   ```bash
   gh workflow run runtime-image.yml --repo flagos-ai/build-infra \
     -f backend=all -f push=true -f rc=false -f version= \
     -f skip_cpp=false -f no_cache=false -f record_only=false
   ```

   单 backend 重试用 `-f backend=<key>`，不要重跑全矩阵。
   `no_cache=true` 只在同名 wheel 需要重新下载时用。
3. 盯进度，每 3 分钟报一次：

   ```bash
   gh run view <run-id> --repo flagos-ai/build-infra \
     --json status,conclusion,jobs \
     -q '{status:.status,conclusion:.conclusion,jobs:(.jobs|length),done:([.jobs[]|select(.status=="completed")]|length),failed:([.jobs[]|select(.conclusion=="failure")]|length)}'
   ```

## 别做

- changelog PR 没合并就派发 → gate 全挂，全矩阵重跑。
- 一个 entry 写两遍（顶部+尾部）→ 25 个文件 diff 变 250 行。
- 失败了去读 workflow 文件 → 报错已经告诉你缺什么，修完直接重发。
- 失败重试用单 backend，不要全量。
- workflow 的 record 步骤会开 packages.yaml PR，记得填 desc_zh / desc_en。
