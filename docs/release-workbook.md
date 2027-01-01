# FlagOS Release Workbook

发版操作手册。每条可直接执行，Ctrl+C 即可复制命令。

> `packaging/flaggems` 每日自动推送到 `flagos-pypi-daily` 的 wheel 用于日常开发。
> 使用者在 runtime 镜像内 `pip install --index-url ...` 覆盖即可，不影响发版流程；
> 镜像内也可直接 `-e FLAGGEMS_VERSION=latest`（每个容器取一次，装不上则容器起不来）。
>
> FlagTree 同样有一条每日线（`flagtree-wheel-daily.yml`），每个后端一个发行名
> （`flagtree-nvidia`、`flagtree-metax`、`flagtree-enflame`、
> `flagtree-ascend-cann9.0.0` …），推送到 `flagos-pypi-daily`，版本形如
> `0.7.1.dev20261015`（只有日期，无 local 段）；`pip install --pre flagtree-nvidia`
> 即取最新，镜像内也可直接 `-e FLAGTREE_VERSION=latest`（发行名由镜像自带，
> 每个容器取一次）。构建所用的 commit
> 不在版本号里，而在 wheel 元数据中：`pip show -v flagtree-nvidia` 会打印
> `Project-URL: Source-Commit, https://github.com/flagos-ai/flagtree/commit/<sha8>`。
> 它与发版线（`flagtree-wheel.yml` → 各 vendor index 的 `flagtree`）
> 互不影响。

## 前置检查

- [ ] `gh auth status` — GitHub CLI 已认证
- [ ] 所有 base Containerfile SDK 版本无需变更

---

## 1. 更新 configs.yaml

确定目标版本号，修改 `configs.yaml`：

```yaml
version: "X.Y.Z"
```

- `flaggems` 这一步**不要留空**：沿用上一版的值即可，`runtime-image.yml` 会把它
  当 `flag_gems==<ver>` 去装，空值会让 runtime 构建直接失败。新版本由步骤 5c 的
  PR 回填。
- **此时不打 tag**。tag 在整个栈验证通过后才打。

```bash
git add configs.yaml && git commit -m "chore: bump version to X.Y.Z"
git push origin main
```

## 2. 构建 base images

> **手动触发**

```bash
gh workflow run base-image.yml -f backend="all" -f push="true"
```

验证方式：
```bash
# 获取 run ID
gh run list -w base-image.yml --limit 1 --json databaseId -q '.[0].databaseId'

# 检查所有 job 状态（替换 RUN_ID）
gh run view <RUN_ID> --json jobs -q '
  [.jobs[] | .name + " | " + .status + " | " + (.conclusion // "running")] | sort | .[]
'
```

全部 backend `completed | success` 则步骤 2 完成。

失败处理：
- **磁盘不足** — `df --output=avail /var/lib/docker | tail -1` 确认；可能需要 `docker system prune`
- **Harbor push 超时** — 检查网络，重试
- **apt/curl 网络错误** — runner 到资源服务器的连通性问题，重试

## 3. 验证 base images + 生成描述

> **手动触发**

```bash
gh workflow run gendoc-base.yml
```

工作流自动：
1. 在每个硬件 runner 上 `docker run` 对应 base 镜像 → verify → `dpkg-query` 抓系统包版本
2. `accumulate` job（ubuntu-latest）收集全部 artifact → 运行 `gen_descriptions.py`
3. 提交到本层本 tag 的 record 分支 `auto/base-changelog-<tag>`（见 §8b）

验证方式：
```bash
# 等 accumulate 完成，确认记录 PR 已带上描述提交
gh pr list --head 'auto/base-changelog-*'
```

- [ ] 确认所有 backend verify 通过（检查 PR 描述中无缺失标注）
- [ ] 系统包版本无意外大版本跳变（gcc、libc 等）
- [ ] Review + merge PR

合并后 `pubdoc-base.yml` + `hugo-site.yml` 自动推送描述到 Harbor 和文档站。
描述 PR 同时携带各页面的 Changelog 一节（由 changelog 文件重算），合入即刷新
Harbor 上的镜像描述。

## 4. 构建 runtime 镜像（cpp wheel 的构建平台）

> **手动触发。** 推到 Harbor，供步骤 5 的 cpp wheel 编译拉取。

```bash
gh workflow run runtime-image.yml -f backend="all" -f push="true"
```

镜像 tag: `:{version}`（如 `:2.2.0`）。此时 configs.yaml 的 `flaggems:` 还是上一版，
没关系：这一步要的是**构建环境**（torch + deps + 编译器齐备），
flag_gems 版本在步骤 6 重建时才对齐。

**这次 push 同样要过 changelog 门禁** —— `runtime/changelogs/<backend>.yaml` 里先写一条
待定条目（`reason` + `reason_zh` 两种语言都要写），说明为什么现在重建（新建 tag /
deps 变更 / **构建平台**）。见 `docs/changelog.md`。

验证方式：
```bash
gh run list -w runtime-image.yml --limit 1 --json databaseId -q '.[0].databaseId'
gh run view <RUN_ID> --json jobs -q '...'  # 同步骤 2
```

全部 backend `completed | success` 则步骤 4 完成。

如果只有部分 backend 需要（比如只验证 nvidia），可以只触发指定 backend：
```bash
gh workflow run runtime-image.yml -f backend="nvidia-cuda13.3"
gh workflow run runtime-image.yml -f backend="nvidia-cuda13.3" -f push="true"
```

## 5. FlagGems 构建 wheels

前置条件：步骤 4 全部完成（或至少目标 backend 完成）—— cpp wheel 在步骤 4 推上去的 runtime 镜像内编译。

### 5a. 在 FlagGems 仓库打 release tag

在 FlagGems 仓库手动打 tag（如 `v5.3.1`），然后触发工作流。

> 周期内需要测到的 RC（候选车道 `flagos-pypi-230`）由 `flaggems-wheel.yml`
> 的 `rc` 行每日自动构建：从 `packaging/flaggems/rc.yaml` 的 release 分支出发，
> 版本 `<rc>.post<UTC 日期>`。切下一个 RC 时改 `rc.yaml` 的 `ref` 与
> `version_base` 两行。

### 5b. 构建 + 推送所有 wheel

> **手动触发**

```bash
gh workflow run wheel-release.yml -f package="flag_gems" -f ref="v5.3.1"
```

工作流自动：
- `python-wheel` (h100)：纯 Python wheel → 推送到全部 14 个 vendor PyPI
- `cpp-wheels` (各硬件 runner)：在本地 runtime 镜像内编译 cpp wheel → 推送到对应 vendor PyPI
- `update-config` (ubuntu-latest)：自动回填 `flaggems:` 字段 → 开 PR

### 5c. Merge PR

验证：
```bash
gh pr list --head auto/flaggems-*
```

Review + merge。

## 6. 重建 runtime 镜像（正式交付镜像）

> **手动触发。** 步骤 5c 的 PR 合并后，`configs.yaml` 的 `flaggems:` 已是新版本，
> 重建一次让交付镜像带上它。基于 Harbor 上最新的 base 镜像 + PyPI 上最新的 wheel。

```bash
gh workflow run runtime-image.yml -f backend="all" -f push="true"
```

`flaggems` 留空 — 自动读取 `configs.yaml` 中的版本。

镜像 tag: `:{version}`（如 `:2.2.0`）—— 与步骤 4 同一个 tag，覆盖它（flat tag 的既定发布模型）。
同样要过 changelog 门禁：这次的待定条目（中英文各一份）写「带上 FlagGems X.Y.Z」。

> **注意：** 步骤 5（FlagGems 迭代测试）可能持续数周，期间步骤 6 会被反复执行。
> 每次 `configs.yaml` 更新 deps 或 FlagGems 修复后，都需要重新构建 runtime 镜像来验证。
> 步骤 8（生成 runtime 描述）只在最终验证通过后执行一次。

## 7. 验证 runtime 镜像（端到端）

在对应硬件的节点上手动验证：

```bash
docker pull harbor.baai.ac.cn/flagos-runtime/flagos-runtime-<vendor>-<backend>:<version>
docker run --gpus all harbor.baai.ac.cn/flagos-runtime/flagos-runtime-nvidia-cuda13.3:<version> \
  python -c "import flag_gems; ..."
```

如果验证失败：
- **包版本不兼容**：调整 `configs.yaml` → 返回步骤 4
- **FlagGems bug**：修补代码 → 重新打 tag → 返回步骤 5

## 8. 更新 runtime 描述

> **手动触发。**

```bash
gh workflow run gendoc-runtime.yml
```

生成 runtime 页面最终版本（含 `flag_gems` 版本号）。Review + merge PR。

> **注意：** 此步骤只在 runtime 镜像最终验证通过后执行一次。
> 描述内容来自 `configs.yaml`，runtime 镜像构建本身不触发此工作流。
> 提交落在 `auto/runtime-changelog-<tag>`，与 record 同一个 PR。

## 8b. 发布 app 镜像描述（Harbor）

app 层与其他两层走同一条线，只是描述源与触发路径不同：

- 描述源 `app/<组件>/<镜像>.md`，由 `gen_descriptions.py --app-only` 生成、
  app 的 record PR 携带（每次 push app 镜像都会刷新）；
- 合入 main 后 `pubdoc-app.yml` 把描述推到 Harbor 的 `flagos-app` 项目。

无需手动触发 —— 记录镜像的 PR 合入即发布。

SGLang 厂商镜像使用独立启动命令时，按镜像名和完整 tag 维护双语正文。
修改后同步提交生成的应用页和 Harbor 描述。换用新 tag 时，生成器只查找新 tag 的正文。

- DTK · [中文](../app/sglang/launch/sglang0.5.18-hygon-dtk26.04/2.3.0-0.4.0/zh-cn.md) · [English](../app/sglang/launch/sglang0.5.18-hygon-dtk26.04/2.3.0-0.4.0/en.md)
- CoreX · [中文](../app/sglang/launch/sglang0.5.18-iluvatar-corex4.5.0/2.3.0-0.4.0/zh-cn.md) · [English](../app/sglang/launch/sglang0.5.18-iluvatar-corex4.5.0/2.3.0-0.4.0/en.md)
- XRE · [中文](../app/sglang/launch/sglang0.5.18-kunlunxin-xre5.37.1/2.3.0-0.4.0/zh-cn.md) · [English](../app/sglang/launch/sglang0.5.18-kunlunxin-xre5.37.1/2.3.0-0.4.0/en.md)

> **一层一个 tag 只有一个 PR。** base / runtime 的 changelog 记录与描述刷新
> 落在同一个分支 `auto/<layer>-changelog-<tag>`：两者都要重写同一批页面，
> 分成两个 PR 必然冲突（#1570）。PR 合入后该分支由 `pubdoc-*.yml` 清理。

## 8c. RC 候选镜像（不发版，只交付给测试）

周期内要拿 RC 分支的 FlagGems / FlagTree / 插件跑起来的镜像，走**单独的 tag**，
正式 tag 不受影响（tag 阶梯见 §9）：

- runtime 打 `:2.3.0rc1` 这类 tag（`runtime-image.yml` 的 `version` 输入），
  app 打 `:2.3.0rc1-<插件版本>`（`vllm-app-image.yml` 的 `version` 输入）；
  base 层没有 RC —— 它照旧用 `configs.yaml version:` 的正式 tag。

  ```bash
  gh workflow run runtime-image.yml -f backend="all" -f rc=true -f push="true" -f version="2.3.0rc1"
  gh workflow run vllm-app-image.yml -f backend="all" -f rc=true -f push="true" \
    -f version="2.3.0rc1" -f vllm_version="0.32.0"
  ```
- 构建 ref 取对应的 RC tag（`--ref v2.3.0rc1`），不取移动的 main：RC 期的镜像
  要能对上测试团队拿到的那份代码。tag 尚未打出时，从当前 main 头构建并在交付说明
  里写明 commit。
- RC wheel 在候选车道 `flagos-pypi-230`（`docs/wheel-info.md`）。车道名是
  `configs.yaml version:` 的函数（`scripts/pypi_lane.py`），不给额外参数；打开
  `rc` 输入即把该车道作为**主索引**，vendor 索引与镜像退为额外索引。普通构建
  不接它，也就不受影响。
- 要装的 RC 版本**按行在生成矩阵时解析一次**（`scripts/rc_pins.py`）：每行的
  `flagtree` / `flag_gems` / `deps`（`flagcx` 在内）/ `deps_app` 里能命中车道的
  pin，换成车道上该行架构与 Python 的最新版本，写进矩阵行；构建日志因此打出
  镜像里实际装的是什么版本。解析不到的车道包是错误，不会静默回退到正式 pin。
- RC 镜像不发版，只是交付给测试：app 层的 RC 构建不要 changelog、不改 status
  matrix（`vllm-app-image.yml` 在 `rc` 下跳过门禁与 record）。runtime 层的 RC
  tag 走 changelog 门禁与 record，沿用原样。

## 9. RC tag 阶梯与 release 分支

RC 期**main 就是 `X.Y.0` 这条线**，tag 逐个打在 main 的历史上；`release-X.Y`
是定版那一刻才从 `vX.Y.Z` 切出来的维护线：

```bash
# RC 期：tag 打在 main 上，逐个新建（不改旧的）
git checkout main && git pull
git tag v2.3.0rc1 && git push origin v2.3.0rc1
# … 修完、重验 …
git tag v2.3.0rc2 && git push origin v2.3.0rc2

# 定版：先打正式 tag，再从它切维护分支
git tag v2.3.0 && git push origin v2.3.0
git push origin v2.3.0:release-2.3
```

**为什么 RC 期不提前切分支。** 提前切等于让 main 立刻进 `X.(Y+1).0` 的开发周期，
而 RC 期是改动最密集、跨后端修复最多的一段 —— 每条 fix 都要回港到分支写两遍，
而这个仓库没有多余的资源同时开两条线。`release-2.2` 就是这个形状：它的 merge-base
恰好是 `v2.2.0`（`6166b419`），此后 main 才 `Bump base version to 2.3.0`。RC 期的
main 本该就是待发的那一版。

**`release-X.Y` 的祖先即是 `vX.Y.Z`。** 分支切出来之后只服务 `vX.Y.1` 这类补丁
tag；main 上抬 `configs.yaml version:` 进下一周期。两者从此分叉，是设计，不是漂移。

**RC tag 不可变，镜像 tag 可以。** 每个 `v2.3.0rcN` 是一个快照，发现问题就发
`rcN+1`，不改旧的。这与 `2.3.0rc1` 这类**镜像** tag 是一对：镜像 tag 在同一个 RC
内可以被重建覆盖（flat tag 语义，见 `CLAUDE.md`），git tag 不会。所以 RC 期间的
镜像要从 tag 构建（`--ref v2.3.0rc1`），而不是从移动的 main —— 交付给测试团队的
得是可复现的那一份。

**正式版靠 RC 期收敛出来。** 定 `v2.3.0` 之前，各组件仓库的 wheel 大都还是 RC
（`flagos-pypi-230` 候选车道，见 §8c），由这些 RC 包构成的 app 镜像是**交付给
其他团队测试**的产物 —— 镜像能跑通不构成发版，只是 RC 期的验证手段。

tag 含义：**这个 commit 上的整套 FlagOS 软件栈（base → runtime → FlagGems →
runtime 重建）已经过验证。** 读 tag 时读它指到的 commit，不要假设 tag 之后目标
没动过。

## 未决改进

- [ ] **泛化自动重试机制** — `gendoc-base.yml` 的 accumulate 已有自触发重试模式
  （restore state branch → 合并 artifact → `missing_versions.py` 查漏 → `gh workflow run`
  自触发，上限 50 次）。应泛化到所有多 backend 构建工作流
  （`base-image.yml`、`runtime-image.yml`、`wheel-release.yml`），避免个别
  runner 因网络 / GitHub 连接波动失联导致整个 release 卡住。

  **需应对的失败场景**（环境原因，重试可能恢复）：GitHub / resource.flagos.net
  间歇性不可达；Harbor 连接暂时超时；runner 暂时离线。

  **不重试的场景**（重试无意义）：runner 磁盘不足（需手动清理）；代码 / 配置错误、
  SDK 安装失败、验证失败（需人介入修复）。
