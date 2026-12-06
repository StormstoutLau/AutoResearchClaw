---
id: arc-stage10-deterministic-fix-targets-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: [arc-stage10-deterministic-fix-targets-RESEARCH]
upstream: arc-stage10-deterministic-fix-targets-RESEARCH
---

# 设计：确定性修复的目标文件回退（P-304）

## 1. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-304-1 | `_apply_deterministic_fixes` 在 `_critical_files` 返回空时，回退到全部 `.py` 文件 | 与 `_repair_critical_issues` 的既有兜底一致；修复器对每个文件都是幂等且无副作用 |
| D-304-2 | 新增带行号 issue 的测试用例 | 真实格式是 `[file.py:26]`，原测试只覆盖 `[file.py]` |
| D-304-3 | `test_repair_guardrails_fixture` 的 3 个止损用例显式禁用确定性修复 | 这些用例断言的是拒绝计数与止损，不是修复器行为；否则 M1 先修好，LLM 不再被调用 |

## 2. 判定规则

- 有明确文件名时只处理这些文件；没有时处理全部 `.py`。
- 修复器返回 `count == 0` 或内容未变化时不消耗修复轮。
- 修复结果必须通过 `ast.parse` + `compile` 才会写回内存。

## 3. 非目标

- 不修改 `_critical_files` 的既有语义（它仍服务于账本与日志）。
- 不修改 `auto_fix_unbound_locals` 的修复策略。
- 不改变止损计数、修复预算与探针判定。

## 4. 验收

见 [CHECKLIST](./CHECKLIST.md)。
