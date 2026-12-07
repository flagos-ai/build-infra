<!--
 Copyright 2026 FlagOS Contributors

 Licensed under the Apache License, Version 2.0 (the "License");
 you may not use this file except in compliance with the License.
 You may obtain a copy of the License at

     http://www.apache.org/licenses/LICENSE-2.0

 Unless required by applicable law or agreed to in writing, software
 distributed under the License is distributed on an "AS IS" BASIS,
 WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 See the License for the specific language governing permissions and
 limitations under the License.
 -->

# TransformerEngine 在各后端的可用性

Megatron 的 `--transformer-impl transformer_engine` 走哪条路、拿到的 TE 包是哪个
版本、是否已在本仓验证过。**「可用」指厂商随 SDK 提供的包，也包括我们自己编的
包**——nvidia 的绑定 wheel、AMD 从源码编的 v2.19、平头哥缓存到 Nexus 的那份，
在表里与厂商包同等对待。这张表随厂商发不发包变化，不随 megatron 版本变化，所以
放在版本目录之外。

**快照日期：2026-12-07。** 「已验证」列是本仓 megatron 线的验证结论；
「？」表示拿到了包但没在本仓跑过，不表示不可用。逐后端的 TE 结论写在该版本
的 `backends/<vendor>.md` 里，这里只做横向对比。

符号：✅ 有可用包（厂商提供或自建）　❌ 无可用包　⚠️ 厂商包已废弃　？ 未确认

| 厂商 | 后端 | Python | 可用包 | 已验证 | 备注 |
|---|---|---|---|---|---|
| AMD | amd-rocm7.2.4 | 3.12 | ✅ | ？ | `2.19.0+5035366`，自己从 ROCm/TransformerEngine v2.19 源码制作；公域无 gfx1100 厂商包（源码制作见 `docs/vendors/amd.md`） |
| 昇腾 | ascend-cann8.5.0 / -910c | 3.11 | ❌ | — | |
| 昇腾 | ascend-cann9.0.0 / -910c | 3.11 | ❌ | — | 之前 RL 走 `local` 验证成功 |
| 昇腾 | ascend-cann9.2.1 / -910c | 3.12 | ❌ | — | |
| 寒武纪 | cambricon-neuware4.7.2 | 3.12 | ✅ | ？ | `2.11.0+mlu0.15.0.pt2.11.0`，cp312 |
| 寒武纪 | cambricon-neuware4.7.6 | 3.12 | ✅ | ？ | `2.15.0+mlu0.16.0.pt2.13.0`，cp312 |
| 燧原 | enflame-tops1.9.29 | 3.12 | ❌ | — | 厂商明确不支持 S60 系列芯片 |
| 燧原 | enflame-tops4.1.6 | 3.12 | ✅ | ？ | `migration==4.0.20261111+gcu` |
| 海光 | hygon-dtk26.04 | 3.10 | ✅ | ？ | 升级前老版本可用；升级后新版本厂商打包错误，反馈后已修复。2026-12-01 重打包版本验证中 |
| 海光 | hygon-dtk26.10 | 3.12 | ❌ | — | 厂商未发布 DTK 26.10 Python 3.12 适配版本 |
| 天数智芯 | iluvatar-corex4.5.0 | 3.12 | ✅ | ？ | `ixte==5.0.0+corex.4.5.0.20260804`，RL 走 `local` 模式验证可行 |
| 天数智芯 | iluvatar-corex5.0.1 | 3.12 | ✅ | ？ | `ixte==5.0.0+corex.5.0.1` |
| 昆仑芯 | kunlunxin-xre5.37.1 | 3.12 | ✅ | 否 | `1.13.0+eb14486d`、`1.13.0+7fc5d8b` 是 cp310 版本，未验证；`2.12.0+747a0fc` 是 cp312 版本，在新环境下缺符号，无法使用 |
| 沐曦 | metax-maca3.8.1.3 | 3.12 | ✅ | ？ | `transformer_engine==2.13.0+b8a251b9.maca3.8.0.0.torch2.10`、`transformer-engine-metax==2.9.0`，均 cp312，两个版本不确定哪个有效 |
| 沐曦 | metax-maca3.10.1.11 | 3.12 | ❌ | — | 厂商未发布此后端版本 |
| 摩尔线程 | mthreads-musa5.2.0 | 3.10 | ✅ | ？ | `2.20.2+ec9e88c5`，cp310 |
| 摩尔线程 | mthreads-musa5.3.0 | 3.12 | ❌ | — | 厂商还没有适配，已反馈给厂商 |
| 英伟达 | nvidia-cuda12.8 | 3.12 | ⚠️ | 否 | 此 CUDA 版本已进入废弃阶段，不再支持 |
| 英伟达 | nvidia-cuda13.0.3 / cuda13.3 | 3.12 | ✅ | ？ | 厂商公域只有 `py3-none-any` 前端包，二进制绑定只覆盖 torch 2.8——改为由我们在 nvcr devel 镜像上用本 `torch==2.13.0+cu130` 自建 `transformer_engine_torch==2.12.0`（见 `packaging/transformer-engine-nvidia/`）。2.12.0 是天花板：2.13+ 需要 cuBLAS ≥ 13.4 |
| 曦望 | sunrise-tangrt1.2.0 | 3.10 | ❌ | — | |
| 清微智能 | tsingmicro-tsm5.6.3 | 3.12 | ❌ | — | 厂商没有 TransformerEngine，用 TE-FL 的 FlagGems 实现 |
| 平头哥 | thead-ppu2.1.0 | 3.12 | ？ | ？ | 厂商预编译版本，修 METADATA 后缓存于 Nexus，尚未测试 |
| 平头哥 | thead-ppu2.2.1 | 3.12 | ✅ | 否 | 纯 Python 包，2.2.1 已实测；设备不支持 FP8/mxfp8 是硬缺陷 |

`spacemit` 只有 config 没有容器（见 `docs/vendors/spacemit.md`），不在此表。
