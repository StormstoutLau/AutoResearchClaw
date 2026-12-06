---
id: arc-stage10-repair-meta-rules-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-stage10-repair-meta-rules-IMPLEMENTATION]
upstream: arc-stage10-repair-meta-rules-IMPLEMENTATION
---

# 检查表：P-308

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 停滞门槛 | 相同诊断不发起第二次请求，记录 `repair_stalled` | ✅ |
| C-2 | 回滚 | error 数增加时保留原文件，记录 `repair_rolled_back` | ✅ |
| C-3 | 格式分级 | 小文件不切换块编辑 | ✅ |
| C-4 | 首轮不受影响 | previous 为空时正常请求 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p308_repair_meta_rules.py` | 3 passed |
| 相关回归（stage10/codegen/repair/symbol/entrypoint） | 369 passed |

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
