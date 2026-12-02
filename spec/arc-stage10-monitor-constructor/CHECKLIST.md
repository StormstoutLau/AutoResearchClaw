---
id: arc-stage10-monitor-constructor-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-02
depends: [arc-stage10-monitor-constructor-IMPLEMENTATION]
upstream: arc-stage10-monitor-constructor-IMPLEMENTATION
---

# 检查表：Stage 10 monitor 构造参数契约（P-264）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 三参构造 | `__init__(config, model, dataset)` 可构造并完成 fit/score | ✅ |
| C-2 | 旧式构造 | `__init__(config)` 仍可运行（既有 healthy project 用例） | ✅ |
| C-3 | 形状不符 | 无候选可 bind 时报告类名与真实签名，不再出现 "(window)" | ✅ |
| C-4 | 内部异常 | 三参构造内部抛 `ValueError` 时保留 "boom" 文本 | ✅ |
| C-5 | 真实产物 | b14 `FrechetAdjointStateMonitor` 构造成功并进入 score | ✅ |
| C-6 | 回归 | 39 passed | ✅ |
| C-7 | 旧逻辑清理 | `_constructor_accepts_config` 与误导文案已删除 | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5（research→finalize） |
| verify-anchor | 11 真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-264，digest_bound=1） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |
