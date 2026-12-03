---
id: arc-stage10-entrypoint-execution-probe-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-03
depends: [arc-stage10-entrypoint-execution-probe-IMPLEMENTATION]
upstream: arc-stage10-entrypoint-execution-probe-IMPLEMENTATION
---

# 检查表：Stage 10 probe 未覆盖入口组合调用（P-271）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 入口执行 | 逐项检查后运行 `main.py`，结果含 `entrypoint` 步 | ✅ |
| C-2 | 非零退出 | `SystemExit(3)` → `failed_step=entrypoint` | ✅ |
| C-3 | 回退标记 | 出现 `WARN: train_model:` 与 `WARN: score:` → 硬失败 | ✅ |
| C-4 | 超时 | 超时只写 note，不判失败 | ✅ |
| C-5 | 入口缺失 | 无 `main.py` 时 skip，不误杀 | ✅ |
| C-6 | 干净入口 | 退出 0 且无告警 → ok | ✅ |
| C-7 | 回归 | probe 35 passed；probe 相关 44 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5（research→finalize） |
| verify-anchor | 锚点全真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-271，digest_bound=1） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |
