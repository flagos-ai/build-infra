# attic/ — 退役后端的 changelog 归档

一个后端从 `configs.yaml` 下线后，它的镜像页面会被删掉，但它的 changelog 不删：
registry 已不再持有那些 tag，文件是它们唯一的痕迹（[`docs/changelog.md`](../docs/changelog.md)）。
本目录就是这些文件的去处，**目录结构逐字保留**原路径，删掉前缀 `attic/` 就是它原来
的位置：

```
attic/base/changelogs/<backend>.yaml
attic/runtime/changelogs/<backend>.yaml
attic/app/<component>/changelogs/<image>.yaml
```

## 收什么

只收「后端已从 `configs.yaml` 移除」的 changelog。判定就是这一条，不看 tag 是否
还能拉下来 —— base/runtime 用后端 key 判断，app 层用公开名
（`scripts/app_public.py`）判断。

## 为什么不删

- 同层的 changelog 规则：tag 不在 registry 了，文件就是它唯一的历史；
- 这些后端将来若重新上线（`add-backend` 流程），文件是它上一次交付到哪里的记录。

归档后这些文件不再参与任何一方：文档站不渲染（它们在 `docs/content/` 之外）、
Harbor 不发布（`upload_descriptions.py` 只读 `docs/data/images.yaml` 里列出的镜像）、
`gen_descriptions.py --changelog-only` 也找不到它们（各自按 layer 目录查）。所以
把文件搬进来，不需要改任何生成器或工作流。

## 不收什么

- 页面（`base/*.md`、`runtime/*.md`、`app/<component>/*.md`、
  `docs/content/*/`）——那些是生成物，直接删，不留档；
- 退役后端的 status matrix 行 —— 那是验证矩阵的数据，随矩阵语义处理，不属于本目录。
