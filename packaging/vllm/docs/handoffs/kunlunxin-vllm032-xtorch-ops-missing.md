# 昆仑芯 P800 XPU — vLLM 0.32.0 `RuntimeError: xtorch_ops is required` 复现指引（厂商 hand-off）

**日期：** 2026-12-01　**报告人：** FlagOS 集成验证

**硬件：** 昆仑芯 P800 OAM　**XRE：** 5.37.1　**python：** 3.12

**栈：** runtime `flagos-runtime-kunlunxin-xre5.37.1:2.3.0` + `vllm==0.32.0+flagos`
+ `vllm-plugin-fl==0.5.0.dev0+g00a52d1.d20261129.xre5.37.1` + `flaggems_vllm==0.3.0.dev20261126`

---

## TL;DR

runtime 2.3.0（2026-11-29 重建）把厂商 attention 包从 `xtorch_ops` 换成
`xflashinfer_ops==0.2.669+463a571c`（厂商当前 xsglang 交付包里携带的版本），
而 vllm-plugin-FL 0.5.0 的 kunlunxin 插件层仍按 `xtorch_ops` 写，
engine init 阶段直接抛错，serve 起不来。

报错点（`vllm_fl/dispatch/backends/vendor/kunlunxin/impl/attention.py:760`）：

```python
if not _KUNLUNXIN_OPS_AVAILABLE:
    raise RuntimeError(
        "xtorch_ops is required for Kunlunxin attention backend. "
        "Please install xtorch_ops for Kunlunxin hardware support."
    )
```

`_KUNLUNXIN_OPS_AVAILABLE` 由同一文件 `:50-58` 的 `import torch_xmlir` +
`import xtorch_ops` 置位，`ImportError` 被吞成 debug 日志 → 构造
`KunlunxinAttentionBackendImpl` 时才炸。

**同一 wheel 里 `activation.py:23` 也 `import xtorch_ops`（调 `xtorch_ops.swiglu`）**，
换包影响的不是 attention 一个点。

---

## 1. 前置检查

```bash
xpu_container --version    # 需 >= 1.0.13
xpu-smi                    # 记下空闲卡号 N
```

`CXPU_VISIBLE_DEVICES` 只收显式序号（不支持 `all`），且序号是**真实卡号**，不能假定 0。

## 2. 起 runtime 容器

```bash
docker rm -f klx-vllm032 2>/dev/null

docker run -d --name klx-vllm032 \
  --runtime xpu -e CXPU_VISIBLE_DEVICES=N \
  -v /data/models:/data/models:ro \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-kunlunxin-xre5.37.1:2.3.0 \
  sleep infinity
```

无 xpu 容器 runtime 时（`/dev/xpuN` 的 N 同样是真实卡号）：

```bash
docker run -d --name klx-vllm032 \
  --device /dev/xpuN --device /dev/xpuctrl \
  -e CXPU_VISIBLE_DEVICES=N \
  -v /data/models:/data/models:ro \
  harbor.baai.ac.cn/flagos-runtime/flagos-runtime-kunlunxin-xre5.37.1:2.3.0 \
  sleep infinity
```

模型目录必须挂，否则报 `HFValidationError: Repo id must be ...`（与真实原因无关）。

## 3. 确认包错配（不装 vllm 也能看到）

```bash
docker exec klx-vllm032 bash -lc '
  python -V
  pip show xtorch_ops        || echo ">>> xtorch_ops NOT installed"
  pip show xflashinfer_ops   | grep -E "^(Name|Version)"
  python -c "import xtorch_ops" || true
'
```

预期：python 3.12；`xtorch_ops` 不存在（`ModuleNotFoundError`）；
`xflashinfer_ops 0.2.669+463a571c` 存在。

## 4. 装 0.32 wheel + 插件

```bash
IDX=https://resource.flagos.net/repository/flagos-pypi-kunlunxin/simple
EXTRA=https://mirrors.cloud.tencent.com/pypi/simple

docker exec klx-vllm032 bash -lc "
  pip install --index-url $IDX --extra-index-url $EXTRA 'vllm==0.32.0+flagos'
  pip install --index-url $IDX --extra-index-url $EXTRA 'vllm-plugin-fl==0.5.0.dev0+g00a52d1.d20261129.xre5.37.1'
  pip install --index-url $IDX --extra-index-url $EXTRA 'flaggems_vllm==0.3.0.dev20261126'
"
```

- `+flagos` 后缀不能省：裸 `vllm==0.32.0` 会落到官方 wheel，换掉 runtime 钉的 torch。
- 插件必须写**带 local label 的完整版本串**。kunlunxin 在
  `packaging/vllm/plugin-build.yaml` 里有 native 构建行，其 wheel 只在本后端的
  runtime 里构建、只传本索引，所以带 `.xre5.37.1`；纯 Python 的
  `0.5.0.dev0+g814b6d3.d20261117` 不会出现在 kunlunxin 索引上。
  PEP 440 在裸 `==<public>` 比较里忽略 local label，短写会匹配到别家构建。
- `flaggems_vllm` 是 0.32 插件在该后端上的必装依赖（FlagGems provider 硬 import）。

索引现状自查：

```bash
pip index versions vllm-plugin-fl \
  --index-url https://resource.flagos.net/repository/flagos-pypi-kunlunxin/simple
```

## 5. 复现 serve 报错

```bash
docker exec klx-vllm032 bash -lc '
  export VLLM_FL_PLATFORM=kunlunxin
  export VLLM_FL_PREFER=flagos
  export USE_FLAGGEMS=1
  export VLLM_FL_FLAGOS_WHITELIST=silu_and_mul,rms_norm,rotary_embedding
  export VLLM_PLUGINS=fl
  export VLLM_FL_DISPATCH_DEBUG=1

  vllm serve /data/models/Qwen3-4B \
    --port 8031 \
    --gpu-memory-utilization 0.4 \
    --enforce-eager \
    --trust-remote-code \
    --max-model-len 2048 2>&1 | tee /tmp/vllm-serve.log
'
```

预期在 engine init 阶段失败，Traceback 尾部：

```
RuntimeError: xtorch_ops is required for Kunlunxin attention backend.
Please install xtorch_ops for Kunlunxin hardware support.
```

**不要**设 `XPU_EVENT_KL3_ENABLE=1`：它是这套 XRE 上的假挂死触发器（异步路径
设备异常 → 约 20 分钟 watchdog 超时），会把「复现不到」变成「卡住不动」。

报错发生在 attention backend 构造期，与编译器（flagtree/triton）、block size、
`USE_RESHAPE_AND_CACHE_FLASH` 均无关，不必试这两条对照。

## 6. 需要回传的证据

```bash
docker exec klx-vllm032 bash -lc '
  pip list | grep -Ei "xtorch|flashinfer"
  # xflashinfer_ops 暴露了哪些 attention / cache 入口
  python -c "import xflashinfer_ops as m; print([n for n in dir(m) if \"attention\" in n.lower() or \"cache\" in n.lower()])"
  # 插件侧还有哪些地方按 xtorch_ops 写
  PLUGIN_DIR=$(python -c "import vllm_fl, os; print(os.path.dirname(vllm_fl.__file__))")
  grep -rn "xtorch_ops" "$PLUGIN_DIR"
'
docker cp klx-vllm032:/tmp/vllm-serve.log ./vllm032-kunlunxin-serve.log
docker exec klx-vllm032 pip list > ./vllm032-kunlunxin-piplist.txt
```

第二条是关键：`xflashinfer_ops` 是否有 `prefill_attention` /
`decode_paged_attention` / `reshape_and_cache[_flash]` / `swiglu` 的等价入口，
决定修法是「插件改 import + 改 kernel 名」还是「厂商继续随 SDK 交付
`xtorch_ops`」，也决定是否把它加回 `configs.yaml` 的 `deps:`。

## 7. 归责与后续

- **归属：** 厂商 SDK 包更名（`xtorch_ops` → `xflashinfer_ops`）与插件侧的
  不一致，与 vLLM 上游、FlagTree、FlagGems 无关。
- **待定：** 插件侧改 import 兼容两份包名（首选，SDK 已停止交付旧包），
  或厂商继续交付 `xtorch_ops`。拿到 §6 第二条的答案后定。
- **未验证：** 本仓 kunlunxin 的 0.32 app 镜像尚未发布（status matrix 两格 ⬜），
  修好之前该行保持待验证。
