---
id: arc-stage10-internal-consistency-repair-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-06
depends: [arc-stage10-internal-consistency-repair-IMPLEMENTATION]
upstream: arc-stage10-internal-consistency-repair-IMPLEMENTATION
---

# 检查表：确定性修复前置、入口不变量与调用点契约（P-303）

## 1. 功能核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 位置参数过多被拦截 | 5 个实参 vs 4 个形参 → `[call_site]` CRITICAL | ✅ |
| C-2 | 合法与可变参数不误报 | 精确匹配、`*args`/`**kwargs` 调用均无问题 | ✅ |
| C-3 | 未知关键字被拦截 | 定义不接受 `epochs` → 报未知关键字 | ✅ |
| C-4 | 确定性修复前置 | 分支未赋值 → 插入 `y = None` 且可 parse | ✅ |
| C-5 | Review 不破坏入口 | 旧 `main.py` 合法、新文件非法 → 保留旧文件 | ✅ |
| C-6 | 回归 | 定向 5 passed；相关 497 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 通过（4 文件 0 违规） |
| step-gate | 5/5 |
| verify-anchor | 7 锚点真实 |
| backflow-audit | 0 |
| step_enforce | 通过（session 定位 + 5/5） |
| console_gen | 一致（已刷新） |
| repo_stats | 一致（代码文件=410, 测试文件=261, P 批次=298） |
| pre-commit | 全绿（10 钩子） |
