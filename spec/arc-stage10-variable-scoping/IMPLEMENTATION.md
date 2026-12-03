---
id: arc-stage10-variable-scoping-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-04
depends: [arc-stage10-variable-scoping-DESIGN]
upstream: arc-stage10-variable-scoping-DESIGN
---

# 实施计划：变量作用域检查的分支范围修复（P-280）

## 1. 计划改动

| 文件 | 计划内容 |
|---|---|
| `researchclaw/experiment/validator.py` | 新增 `_stmt_range`、`_collect_branch_bindings`、`_branch_assigns_all`、`_conditional_scoping_risks`；重写 `check_variable_scoping` 与 `auto_fix_unbound_locals` |
| `tests/test_rc_validator.py` | 增加 b20 假阳性模式、if/else 全路径、else 内使用、嵌套 if、真实风险仍报错、auto-fix 不插入假阳性 |
| `spec/arc-stage10-variable-scoping/CHECKLIST.md` | 实施后回填验收与门禁 |

## 2. 实施顺序

1. 实现共享风险检测器。
2. 接入 `check_variable_scoping`。
3. 接入 `auto_fix_unbound_locals`。
4. 补测试并跑定向回归。
5. 回填 CHECKLIST，跑完整门禁。

## 3. 边界

- 不改变 `deep_validate_files` 的调用点与告警文案。
- 不改变 CodeAgent 的 critical/warning 分类。
- 不新增依赖。
