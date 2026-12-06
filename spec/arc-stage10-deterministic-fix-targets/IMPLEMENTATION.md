---
id: arc-stage10-deterministic-fix-targets-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: [arc-stage10-deterministic-fix-targets-DESIGN]
upstream: arc-stage10-deterministic-fix-targets-DESIGN
---

# 实施：确定性修复的目标文件回退（P-304）

## 1. 改动

| 文件 | 变更 |
|---|---|
| `researchclaw/pipeline/code_agent.py` | `_apply_deterministic_fixes` 在 `_critical_files` 为空时回退到全部 `.py` 文件 |
| `tests/test_p303_codegen_invariants.py` | 新增 `test_deterministic_fix_handles_line_numbered_rows` |
| `tests/test_repair_guardrails_fixture.py` | 3 个止损用例显式将 `auto_fix_unbound_locals` 置为无操作 |

## 2. 行为

- 作用域 CRITICAL 行（`[models.py:26]`）不再因正则不匹配导致修复器空转；回退后 `models.py` 会被修复并复检。
- 止损用例仍按原语义验证「同一原因两次停止」「关闭止损后跑满预算」「交替原因不触发止损」。

## 3. 验证

- 定向：`test_p303_codegen_invariants.py` + `test_repair_guardrails_fixture.py` 共 15 passed。
- 相关回归：`-k "code_agent or codegen or stage10 or entrypoint or validator or repair"` 498 passed。

## 4. 边界

- 回退只扩大目标集合，不会修改不相关文件：修复器仅在检测到同类模式时产生变更。
- `_critical_files` 的解析结果仍用于账本与日志，语义不变。
