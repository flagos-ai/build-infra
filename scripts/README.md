# scripts/ — 脚本索引

入口文档。`packaging/` 下的代码改动（workflow 引用、verify 矩阵）都挂在这些脚本上，
先在此定位，再 grep 读最小片段。

## 索引

| 脚本 | 用途 | CI 引用 |
|---|---|---|
| `generate_matrix.py` | 从 configs.yaml 生成 CI matrix JSON（trigger/runtime/verify 等 workflow 的矩阵源） | ✅ |
| `runner_info.py` | `build-config.yml runners` 的唯一读取处：`labels_for()` 取 `runs-on`，`alias_for()` 取同机 ssh 别名 | ✅ |
| `run_flags.py` | `build-config.yml run` 的唯一读取处：`docker_flags()` 按 toolkit → raw → default 取 `docker run` 设备 flags（只声明 toolkit_cmd 的包装命令直接报错，不静默返回空），`launch_tiers()` 给文档页提供启动层级 | ✅ |
| `select_idle_device.py` | vLLM / Megatron verify 启动前的节点侧空闲卡探测（共享同一实现）：覆盖 build-config.yml `run.vendors` 全部 14 个厂商；SMI 命令与重试默认值对齐 FlagGems `tools/gpu_check_<vendor>.sh`。选前 N 张（`--count`，默认 1）无计算进程的卡；SMI 能顺便暴露计算进程时判忙并在失败报告中列出每张卡的用量/利用率和进程属主；显存/利用率仅作诊断，不设阈值；SMI 无法列出计算进程的厂商（如 `evas`、`tsingmicro`）保留取首张卡并在报告中注明；无空闲卡时每 120s 重试、最长 600s（`VERIFY_IDLE_DEVICE_POLL_SECONDS`/`VERIFY_IDLE_DEVICE_MAX_WAIT_SECONDS`，旧名 `VLLM_VERIFY_DEVICE_*` 仍兼容）；`--docker-env` 按厂商输出 `*_VISIBLE_DEVICES` 形式的 docker `-e` pin，多卡时为逗号分隔的卡号，stdout 默认输出卡号 | ✅ |
| `app_env.py` | configs.yaml `env.app` / `app_launch` 的唯一解析处：`app_env()` 合并裸 app 键与版本限定覆盖键（`vllm0.32.0`），`launch_flags()` 取应用层推荐的额外 `docker run` 选项；build 矩阵、bundle 与 docs 生成共用 | ✅ |
| `backend_enabled.py` | configs.yaml `enabled: false`（冻结后端）的唯一判定处，build 侧与状态报告共用 | — |
| `check_disk_space.py` | 每个镜像构建 workflow 的第一步：向 `docker info` 要 data root，按它所在文件系统的空闲量判定（`--min-gb`），并报告 workspace / containerd root；替代了只在 workspace 卷上看的 `df -P .` | ✅ |
| `build_base.py` | 构建 base 镜像（`--dry-run` / `--push`） | ✅ |
| `build_runtime.py` | 构建 runtime 镜像（解析 configs.yaml DEPS/编译器/FlagGems 版本 → build args） | — |
| `pypi_lane.py` | 候选车道的唯一解析处：`lane_repo()` 从 configs.yaml `version:` 推出仓名（`2.3.0` → `flagos-pypi-230`），`lane_url()` 再把仓名解析成该行节点能访问的索引 URL（宿主按 build-config.yml `nexus_overrides` 走） | ✅ |
| `rc_pins.py` | RC 行的 pin 解析：拿 release pin 的版本标签（`flagtree==0.7.0+amd3.6` → 车道上的 `amd3.6`），按该行的 Python / 架构取车道上最新的 wheel，一次解析整行（`resolve_row()`，生成矩阵时调用）；插件没有 release pin，标签由 `vllm_plugin.py` 按车道推。车道缺该 wheel 直接报错 | ✅ |
| `base_image_status.py` | 读已推送 base 镜像 revision/version OCI label，判定镜像是否过期 | — |
| `runtime_image_status.py` | runtime 镜像状态对比（`HARBOR_USER`/`HARBOR_PW` 环境变量） | — |
| `build_cpp_wheel.sh` | 在 runtime 镜像内构建 `flag-gems-cpp-<vendor>` wheel（env: `FLAGGEMS_REF`/`FLAGGEMS_CPP_VENDOR`/`FLAGGEMS_CMAKE_ARGS`/`SETUPTOOLS_SCM_PRETEND_VERSION`/`FLAGGEMS_BUILD_DEPS`） | — |
| `verify_base.py` | 从 build-config.yml 取 verify 命令，`docker run --rm <image> <verify-cmd>` | ✅ |
| `verify_runtime.py` | 拉镜像跑 runtime 内验证（flag_gems 简单 op）；`--image REF` 校验本地刚构建的镜像、不拉取 | ✅ |
| `verify-cpp-fixes.sh` / `verify-cpp-ops.py` | C++ wheel 修复验证 / C++ op 安装后验证 | ✅ |
| `verify_collect_cells.py` | verify-driver plan 任务：读 status matrix YAML，收集 ⬜ cell → matrix JSON | ✅ |
| `verify_dispatch_build.py` | verify-driver build 任务：读合并的 result JSON，对通过 cell 派发构建 | ✅ |
| `verify_record_results.py` | verify-driver record 任务：聚合逐 cell 结果，写符号、失败入 debug 队列 | ✅ |
| `verify_open_pr.py` | verify-driver record 任务：结果落定后开 PR | ✅ |
| `verify-debug-loop` | 验证调试循环辅助脚本（verify-orchestrator.md §4.2 引用） | — |
| [`nodes/actions-runner/`](nodes/actions-runner/README.md) | PAI-DSW pod 上的自托管 runner 守护（无 systemd：supervisord program + 重启循环） | — |
| `annotate_version_tsv.py` | extract 任务：版本 TSV 打标注 → GitHub artifact | ✅ |
| `collect_version_tsvs.py` | accumulate 任务：git state 分支跨 retry 持久化版本 TSV | ✅ |
| `finalize_descriptions.py` | 描述文档定稿（review-gated PR 用，`--done` 两模式） | ✅ |
| `cpp_matrix.py` | C++ wheel 构建矩阵生成 | ✅ |
| `render_status_matrix.py` | 渲染 status matrix（源 = `packaging/<app>/status_matrix.<app>.yaml`） | ✅ |
| `record_image.py` | 镜像 push 后记录（`--layer base|runtime` 回填 changelog 日期；app 写 `image_tag` + 重渲文档）并开 PR | ✅ |
| `git_ops.py` | `record_image.py` / `gen_wheel_info.py` 共用的 git / GitHub 操作与 `REPO_ROOT` | — |
| `release_wheel.py` | 通用 release 主脚本（`--package flag_gems` / `transformer_engine`）：build-python / upload-python 主流程共享，FlagGems 专属 build-cpp / upload-cpp / update-config 子命令保留（勿当测试用） | ✅ |
| `pypi_publish.py` | release 脚本共用的 twine 上传与 public-PyPI opt-in 逻辑 | — |
| `clone-ref.sh` | 发布线浅克隆组件仓：分支/tag，或 `pull/<N>` 取 PR 头（只验证不发布） | ✅ |
| `sign-rpms.sh` / `test_sign_rpms.py` | 发布线上传前在隔离密钥环中用 `RPM_GPG_PRIVATE_KEY` 对 `.rpm` 执行 `rpmsign` 签名并校验，及三发行版容器 `gpgcheck=1` 自测 | ✅ |
| `install-git-hooks.sh` | 安装 git hooks（status matrix pre-commit 用） | — |
| `version.py` | `image_version()` — 从 configs.yaml 取 flat tag | — |
| `vllm_plugin.py` | vllm-plugin-FL 的 native label / pin / tag 三态互转（唯一推导处；`pin` 幂等；`--lane` 指定共享车道的 label 规则） | — |
| `docs/gen_data.py` | docs 管线第 1 步：解析 configs.yaml + Containerfile + build-config.yml → `docs/data/images.yaml` | ✅ |
| `docs/gen_descriptions.py` | docs 管线第 2 步：images.yaml → Hugo 页 + 仓内 readme（含 `--check` 漂移比对） | ✅ |
| `docs/extract_versions.py` | gendoc：在镜像内抽取系统包版本 → TSV | ✅ |
| `docs/upload_descriptions.py` | pubdoc：把描述推到 Harbor | ✅ |
| `docs/missing_versions.py` | 查漏：哪些后端缺版本 TSV | ✅ |
| `docs/check_knowledge.py` | 知识层索引校验（workflow 表 / 技能边界 / 孤立文档 / 厂商页） | ✅ |
| `check_flagtree_contract.py` | flagtree 各后端 stage 的预编译输入（含 `LLVM_HASH`）与上游 `python/setup_tools/utils/*.py` 声明比对，抓 cache key 迁移与版本落后 | ✅ |
| `flagtree_plan.py` | flagtree 两条 wheel 线（daily / rc）的矩阵生成：版本、发行名、builder 镜像、runner、已发布跳过 | ✅ |

`docs/` 子目录 = 文档/描述生成流水线（上方 `docs` 各线），与顶层 `docs/` 站点目录
不是一回事：顶层放 Hugo 站点与人读文档，这里放生成它的脚本。

## 约定

- `verify-*` 前缀 = verify 驱动（`docs/verify-orchestrator.md`）的组件；脚本间用
  JSON 文件交接（matrix → result），改动交接格式时同步改两端。
- 新增脚本：一句「用途 + 是否 CI 引用」补进上表；删除/改名脚本必须同步本表与
  `.github/workflows/` 引用。
