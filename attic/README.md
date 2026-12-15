# attic/ — 退役后端的归档

一个后端从 `configs.yaml` 下线后，属于它的东西不删，搬到这里。**目录结构逐字保留**
原路径，删掉前缀 `attic/` 就是它原来的位置：

```
attic/base/<backend>                          base Containerfile
attic/packaging/flagtree/<backend>            FlagTree 的 builder Containerfile
attic/configs.yaml                            退役后端的 vendors 行（见下）
attic/base/changelogs/<backend>.yaml          各层的 changelog，路径同原处
attic/runtime/changelogs/<backend>.yaml
attic/app/<component>/changelogs/<image>.yaml
```

`attic/configs.yaml` 是唯一一处不按路径逐字保留的：`configs.yaml` 只有一份，
退役的行只能搬到同一个文件里，所以它们合成一个 `vendors:` 树，文件头逐条记着每个
块的来源 commit 与 PR。

## 收什么

只收「后端已从 `configs.yaml` 移除」的东西。判定就是这一条，不看 tag 是否还能
拉下来 —— base/runtime 用后端 key 判断，app 层用公开名（`scripts/app_public.py`）
判断。

## 为什么不删

- **changelog**：tag 不在 registry 了，文件就是它唯一的历史（[`docs/changelog.md`](../docs/changelog.md)）；
- **base Containerfile**：唯一的构建配方，平台相关的注释（SDK 安装方式、设备行为、
  历史）不在别处；
- **FlagTree builder Containerfile**（`packaging/flagtree/<backend>`）：同理，那是这条
  线编译器的构建配方，`packaging/flagtree/backends.yaml` 里的行依赖它；
- **configs 行**：deps / env / SDK 组件的当时取值；
- 这些后端将来若重新上线（`add-backend` 流程），这几样就是起点，而不是凭记忆重写。

归档后它们不参与任何一方：文档站不渲染（在 `docs/content/` 之外）、Harbor 不发布
（`upload_descriptions.py` 只读 `docs/data/images.yaml` 里列出的镜像）、
`gen_descriptions.py --changelog-only` 找不到（按 layer 目录精确查）、
`build_base.py` / `generate_matrix.py` / `gen_data.py` 只看 `base/<name>` 这个精确
路径、没有任何脚本 glob 或 rglob `configs.yaml`。所以搬进来不需要改任何生成器或
工作流。

## 不收什么

- 页面（`base/*.md`、`runtime/*.md`、`app/<component>/*.md`、
  `docs/content/*/`）——那些是生成物，删掉，不留档（#2339）；
- 退役后端的 status matrix 行 —— 那是验证矩阵的数据，随矩阵语义处理，不属于本目录。
