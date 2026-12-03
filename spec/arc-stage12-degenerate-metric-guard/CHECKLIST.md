---
id: arc-stage12-degenerate-metric-guard-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-03
depends: [arc-stage12-degenerate-metric-guard-IMPLEMENTATION]
upstream: arc-stage12-degenerate-metric-guard-IMPLEMENTATION
---

# 检查表：Stage 12 退化指标仍被放行（P-270）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 条件全同 | 3 个 per_condition 值均 0.5 → `metric_degenerate` FAILED | ✅ |
| C-2 | 条件不同 | 0.3/0.7/0.6 → DONE | ✅ |
| C-3 | 回退信号 | 主指标 0.5 + `WARN: train_model:` + `WARN: score:` → `metric_fallback` FAILED | ✅ |
| C-4 | 不误杀 | 单个 0.5 且无回退告警不触发新门 | ✅ |
| C-5 | 门禁记录 | `metric_quality` / `exit_class=metric_invalid` | ✅ |
| C-6 | 回归 | fabrication 13 passed；executor 212 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5（research→finalize） |
| verify-anchor | 锚点全真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-270，digest_bound=1） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |
