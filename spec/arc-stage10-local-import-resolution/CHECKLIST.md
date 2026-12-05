---
id: arc-stage10-local-import-resolution-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-05
depends: [arc-stage10-local-import-resolution-IMPLEMENTATION]
upstream: arc-stage10-local-import-resolution-IMPLEMENTATION
---

# 检查表：Stage 10 本地导入解析（P-296）

## 1. 功能核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 静态检查命中 | `experiment_config` + 本地 `config.py` → `[imports]` | ✅ |
| C-2 | 静态检查不误报 | 正确本地 import、第三方缺失、符号不存在均 0 问题 | ✅ |
| C-3 | smoke 升级 | 改名残留 → failures 点名 `main.py`，warnings 为空 | ✅ |
| C-4 | 第三方保持 warning | `definitely_not_installed_xyz` 仍 warning | ✅ |
| C-5 | 回归 | 相关 99 passed，定向 9 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 通过 |
| step-gate | 5/5 |
| verify-anchor | 锚点真实 |
| backflow-audit | 0 |
| step_enforce | digest_bound=1 |
| console_gen | 一致 |
| repo_stats | 一致 |
| pre-commit | 全绿 |
