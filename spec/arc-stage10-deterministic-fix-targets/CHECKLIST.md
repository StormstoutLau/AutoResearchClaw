---
id: arc-stage10-deterministic-fix-targets-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-06
depends: [arc-stage10-deterministic-fix-targets-IMPLEMENTATION]
upstream: arc-stage10-deterministic-fix-targets-IMPLEMENTATION
---

# 检查表：确定性修复的目标文件回退（P-304）

## 1. 功能核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 带行号行可命中 | `[models.py:26] ... UnboundLocalError` → 插入 `x = None` | ✅ |
| C-2 | 无文件名时回退全部 .py | 目标集合为空 → 遍历交付模块 | ✅ |
| C-3 | 止损语义不变 | 3 个 guardrail 用例在修复器禁用后通过 | ✅ |
| C-4 | 回归 | 定向 15 passed；相关 498 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 通过（4 文件 0 违规） |
| step-gate | 5/5 |
| verify-anchor | 7 锚点真实 |
| backflow-audit | 0 |
| step_enforce | 通过（session 定位 + 5/5） |
| console_gen | 一致（已刷新） |
| repo_stats | 一致（代码文件=410, 测试文件=261, P 批次=299） |
| pre-commit | 全绿（10 钩子） |
