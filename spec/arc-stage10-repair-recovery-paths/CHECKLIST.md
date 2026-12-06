---
id: arc-stage10-repair-recovery-paths-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-stage10-repair-recovery-paths-IMPLEMENTATION]
upstream: arc-stage10-repair-recovery-paths-IMPLEMENTATION
---

# 检查表：P-307

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 入口恢复 | 被拒后写入的 `main.py` 满足 `entrypoint_issues` | ✅ |
| C-2 | 不绕过门禁 | 恢复候选走同一 `_new_contract_issues` | ✅ |
| C-3 | 无法恢复时不变 | 保持原文件并记录日志 | ✅ |
| C-4 | 符号切片 | 块编辑失败后按符号重试，结果可编译 | ✅ |
| C-5 | 错误定义不落盘 | 定义错名字返回 None | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p307_recovery_paths.py` | 5 passed |
| 相关回归（stage10/codegen/symbol/entrypoint/recovery） | 249 passed |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 待运行 |
| step-gate | 待运行 |
| verify-anchor | 待运行 |
| backflow-audit | 待运行 |
| step_enforce | 待运行 |
| console_gen | 待运行 |
| repo_stats | 待运行 |
| pre-commit | 待运行 |
