---
id: arc-stage10-variable-scoping-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-04
depends: [arc-stage10-variable-scoping-RESEARCH]
upstream: arc-stage10-variable-scoping-RESEARCH
---

# 设计：变量作用域检查的分支范围修复（P-280）

## 1. 总原则

- 只在“使用点可能越过赋值所在分支”时报告风险。
- 同一分支内的使用、if/else 全路径赋值后的使用，不报告。
- 真实风险仍保留 `UnboundLocalError` 文案，CodeAgent 继续按 critical 处理。
- 检查器与自动修复共用同一风险判定，避免“告警不报但自动插入 `= None`”。

## 2. 决策

| ID | 决策 |
|---|---|
| D-280-1 | 为每个 if 分支记录 `(branch_start, branch_end, if_lineno)`；使用点落在该范围内视为安全 |
| D-280-2 | `if/else`（含 elif 链）每个分支都赋值时，if 结束行之后的使用视为安全 |
| D-280-3 | 嵌套 if 使用自己的分支范围；外层分支范围不得覆盖内层 if 之后的未赋值路径 |
| D-280-4 | `check_variable_scoping` 与 `auto_fix_unbound_locals` 共用 `_conditional_scoping_risks`，自动修复只对真实风险插入 `= None` |
| D-280-5 | 非 if 直接子节点中的 for/with/try 赋值继续视为“函数级已绑定”，避免旧回归 |

## 3. 判定规则

```text
risk(var) =
  exists Load(line L) after first conditional assignment
  and L not inside any branch that assigns var
  and L after no complete if/else assignment
  and var not bound by a non-if child
```

- `if flag: x=1; return x` → risk。
- `if flag: x=1 else: x=2; return x` → 无风险。
- `if flag: x=1; use(x)`（同一分支）→ 无风险。
- `if flag: x=1 else: use(x)` → risk。
- `if a: if b: x=1; use(x)` → risk（外层范围不掩盖内层）。

## 4. 兼容性

- 告警文案与 `critical` 归类保持不变。
- `auto_fix_unbound_locals` 对真实风险仍在 if 前插入 `var = None`。
- 历史测试 `test_auto_fix_does_not_clobber_loop_assigned_var` /
  `..._with_bound_var` / `..._still_seeds_genuine_if_only_var` 必须继续通过。

## 5. 非目标

- 不分析 `try/except` 的部分赋值路径。
- 不做跨函数闭包捕获分析。
