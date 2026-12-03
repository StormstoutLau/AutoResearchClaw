---
id: arc-stage12-degenerate-metric-guard-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage12-degenerate-metric-guard-RESEARCH]
upstream: arc-stage12-degenerate-metric-guard-RESEARCH
---

# 设计：Stage 12 退化指标仍被放行（P-270）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 新增纯函数 `degenerate_metric_reason(stdout, metrics, structured_results, stderr)` | 把规则散落在 `_execute_experiment_run` | 纯函数可直接单测，不依赖 sandbox |
| D-2 | 优先读取 `structured_results`，否则解析 stdout 的 `METRICS_JSON:` 行 | 只看 `result.metrics` | `per_condition` 只在 JSON 里，扁平 metrics 看不到条件差异 |
| D-3 | 规则一：`per_condition` ≥2 个有限数值且 `max-min ≤ 1e-9` → `metric_degenerate` | 只看主指标是否 0.5 | 所有条件相同是更强的“未执行”信号，且不依赖指标语义 |
| D-4 | 规则二：主指标恰为 0.5 且 stderr 同时含 `WARN: train_model:` 与 `WARN: score:` → `metric_fallback` | 任意一个 WARN 即失败 | 单条告警可能是局部问题；至少训练与评分都回退才判退化 |
| D-5 | 在 P-247 指标契约之前执行，记录 gate `metric_quality`，`exit_class=metric_invalid`，返回 FAILED | 作为警告继续 | 退化指标进入写作阶段的代价远高于失败重跑 |
| D-6 | 不加配置开关，不改 harness 的 `try_call` 回退 | 用开关默认关闭 | 新规则只拒绝明确的退化形态，默认开启 |

## 2. 接口

```python
# _execution.py
_CHANCE_METRIC = 0.5
_FALLBACK_WARNING_MARKERS = ("WARN: train_model:", "WARN: fit_calibration:", "WARN: score:")

_metrics_json_payload(stdout: str) -> dict | None
degenerate_metric_reason(*, stdout, metrics, structured_results, stderr) -> str | None
```

## 3. 行为

```text
Stage 12 完成一次运行
  ├─ 无有限指标 → 既有 zero-metrics 门失败
  ├─ per_condition 全部相同 → metric_quality fail (metric_degenerate)
  ├─ 主指标=0.5 且 train/score 回退告警 → metric_quality fail (metric_fallback)
  └─ 其他 → 进入 P-247 指标契约
```

## 4. 非目标

- 不改 harness 回退策略与 Stage 11 期望生成。
- 不改 P-247 的有限性/方向/n_eval 规则。
- 不在本批重跑完整 Stage 10-12。

## 5. 验收

见 [RESEARCH §6](./RESEARCH.md) A-1..A-6。
