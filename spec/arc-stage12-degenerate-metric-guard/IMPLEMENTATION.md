---
id: arc-stage12-degenerate-metric-guard-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage12-degenerate-metric-guard-DESIGN]
upstream: arc-stage12-degenerate-metric-guard-DESIGN
---

# 实施：Stage 12 退化指标仍被放行（P-270）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/stage_impls/_execution.py` | 新增 `_metrics_json_payload` 与 `degenerate_metric_reason`；在指标契约前执行 `metric_quality` 门 |
| `tests/test_fabrication_guards.py` | 新增 3 例：条件全同拒绝、条件不同放行、0.5+回退告警拒绝 |

## 2. 实现要点

- **条件差异**：从 `structured_results` 或 stdout `METRICS_JSON:` 读取
  `per_condition`，≥2 个有限数值且极差 ≤1e-9 即判退化。
- **回退信号**：主指标恰为 0.5 且 stderr 同时包含 `WARN: train_model:`
  与 `WARN: score:`，判为 harness 回退。
- **失败语义**：写 `gate_report` 的 `metric_quality`（`status=fail`，
  `exit_class=metric_invalid`），返回 FAILED，不进入 P-247 契约。
- **无误杀**：单个 0.5 且无条件差异/无回退告警仍按原流程处理。

## 3. 测试

```text
python -m pytest tests/test_fabrication_guards.py -q        → 13 passed
python -m pytest tests/test_rc_executor.py -q               → 212 passed
```

## 4. 边界

- 未改 harness 的 `try_call` 回退策略。
- 未改 Stage 11 期望生成与 P-247 契约规则。
- 未部署 B 站、未重跑完整 Stage 10-12。
