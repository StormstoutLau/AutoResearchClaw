---
id: arc-stage10-entrypoint-execution-probe-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-entrypoint-execution-probe-DESIGN]
upstream: arc-stage10-entrypoint-execution-probe-DESIGN
---

# 实施：Stage 10 probe 未覆盖入口组合调用（P-271）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/integration_probe.py` | PROBE_SCRIPT 新增 `_run_entrypoint` 与回退标记常量；`run()` 末尾执行 `main.py` 并产出 `entrypoint` 步 |
| `tests/test_integration_probe.py` | 新增 `TestEntrypointProbe` 4 例；既有 last-step 断言改为按步查找 |

## 2. 实现要点

- **真实入口**：`[sys.executable, "-B", "main.py"]`，`cwd=exp_dir`，120s 超时。
- **回退即失败**：stderr 命中 `WARN: train_model:` / `WARN: fit_calibration:` /
  `WARN: score:` 任一即返回 `failed_step=entrypoint`。
- **退出码**：非零退出同样硬失败，错误文本保留末 400 字符。
- **不误杀**：超时只写 note；`main.py` 缺失只写 skip 步。
- **结果协议**：复用既有 `_result` / `steps` / `files`，Stage 10 现有的
  probe 失败处理与 repair 路径无需改动。

## 3. 测试

```text
python -m pytest tests/test_integration_probe.py -q                    → 35 passed
python -m pytest tests/test_integration_probe.py \
  tests/test_monitor_input_contract.py tests/test_entry_completeness.py -q → 44 passed
```

## 4. 边界

- 未改生成侧 `try_call` 回退与提示词。
- 未改 Stage 12 退化指标门。
- 未部署 B 站、未重跑完整 Stage 10-12。
