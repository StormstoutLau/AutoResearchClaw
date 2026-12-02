---
id: arc-stage10-monitor-constructor-names-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-03
depends: [arc-stage10-monitor-constructor-names-IMPLEMENTATION]
upstream: arc-stage10-monitor-constructor-names-IMPLEMENTATION
---

# 检查表：Stage 10 monitor 构造参数名映射（P-265）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 名称映射 | `(model, config)` 顺序收到正确 model/config | ✅ |
| C-2 | 三参顺序 | `(config, model, dataset)` 仍正确 | ✅ |
| C-3 | bind 预检 | 缺失必填参数时退回位置候选 | ✅ |
| C-4 | 形状不符 | 无候选可 bind 时仍报类名与真实签名 | ✅ |
| C-5 | 真实产物 | b15 `OutputPredictionErrorMonitor` 完成 fit/score | ✅ |
| C-6 | 连续 monitor | b15 前 6 个 monitor 全部通过 | ✅ |
| C-7 | 回归 | 40 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5（research→finalize） |
| verify-anchor | 10 真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-265，digest_bound=1） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |
