---
id: arc-stage12-degenerate-metric-guard-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-prior-artifact-stage-filter-IMPLEMENTATION]
upstream: arc-stage10-prior-artifact-stage-filter-IMPLEMENTATION
---

# 调研：Stage 12 退化指标仍被放行（P-270）

## 1. 现场事实（B 站 b18r2）

| 事实 | 证据 |
|---|---|
| P-269 部署后 Stage 12 单阶段重跑成功：2.6s，`status=done` | 站上 `stage-12/stage_health.json` |
| sandbox 已使用当前交付：`data.py` 12,472 B、含 `monitors_advanced.py`、无 `adjoint_monitors.py` | 站上 `stage-12/runs/sandbox/_project_1/` |
| `run-1.json`：`status=completed`，`primary_metric=0.5` | 站上 `stage-12/runs/run-1.json` |
| `per_condition` 三个 monitor 全部 0.5 | 同上 stdout `METRICS_JSON` |
| stderr 显示训练/评分实际失败：`train_model() takes 2 positional arguments but 3 were given`、`fit_calibration`/`score` 索引错误 | 同上 |
| `metric_contract.json` 判 `ok: true`（只有 1 个有限值） | 站上 `stage-12/metric_contract.json` |
| Stage 11 期望为空：`metric/direction/baseline/canary/expected_conditions` 全为 null | 站上 `stage-11/metric_expectation.json` |

## 2. 代码根因

| 事实 | 证据 |
|---|---|
| Stage 12 的硬门只检查“至少一个有限数值”，不检查数值是否退化 | [\_execution.py](../../researchclaw/pipeline/stage_impls/_execution.py#L769) |
| P-247 指标契约只校验有限性、方向、n_eval、baseline/canary；期望为空时对“所有条件相同”无感知 | [\_execution.py](../../researchclaw/pipeline/stage_impls/_execution.py#L864) |
| 生成入口用 `try_call` + 0.5 兜底；属性/签名失败只写 stderr，主流程仍返回 0.5 | 站上 `run-1.json` stderr |
| `per_condition` 的方差没有进入任何门禁 | 站上 `metric_contract.json` |

## 3. 影响

1. 一个“所有条件都 0.5”的实验会被当作成功，继续进入 Stage 13 写作。
2. 训练/评分回退是静默的：只有 stderr，指标层面完全看不出来。
3. 论文阶段会把随机水平当作实验结果。

## 4. 结论

Stage 12 必须在有限性之外增加“指标质量”判定：条件之间完全无差异，或主指标恰为随机基线且同时出现训练/评分回退告警，都应显式失败。

## 5. 非目标

- 不修改实验 harness 的 `try_call` 回退策略。
- 不修改 Stage 11 期望生成与 P-247 契约的既有规则。
- 不在本批重跑完整 Stage 10-12。

## 6. 验收

| ID | 判据 |
|---|---|
| A-1 | `per_condition` ≥2 个数值且完全相同 → `metric_degenerate` 失败 |
| A-2 | 条件值不同 → 仍可 DONE |
| A-3 | 主指标恰为 0.5 且同时出现 `WARN: train_model:` 与 `WARN: score:` → `metric_fallback` 失败 |
| A-4 | 单个 0.5 但无回退告警不误杀 |
| A-5 | 门禁记录 `metric_quality` 与 `exit_class=metric_invalid` |
| A-6 | 定向与相关回归全绿 |
