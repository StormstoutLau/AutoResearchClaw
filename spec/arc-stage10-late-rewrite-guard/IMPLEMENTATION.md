---
id: arc-stage10-late-rewrite-guard-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-late-rewrite-guard-DESIGN]
upstream: arc-stage10-late-rewrite-guard-DESIGN
---

# 实施：P-317 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/code_agent.py` | 新增 `_guard_rewrites(before, after)`：逐文件比较，语法或契约退化时回退旧版本，写 `late_rewrite_guard.json`；在 `_review_loop` 的 `files.update(fixed)` 后、`_protect_entrypoint` 前调用 |
| `tests/test_p317_late_rewrite_guard.py`（新增） | 7 例：语法退化、符号退化、干净重写接受、无蓝图仍守语法、新文件放行、诊断内容、相同内容不触发 |
| `spec/arc-stage10-late-rewrite-guard/` | 本批四文档 |

无新增依赖：语法用 `_parses`（`ast` + `compile`），契约用 `file_contract_violations`。

## 2. 行为变化

1. Review 重写 data.py 但引入语法错误 → 保留 Review 前版本，阶段继续。
2. Review 重写丢掉声明符号 → 保留旧版本。
3. 干净重写照常接受。
4. 每次拒绝写 `stage-10/late_rewrite_guard.json`，含前后字节数。

## 3. 验证

- 定向 `tests/test_p317_late_rewrite_guard.py`：7 passed。
- Review/entrypoint/symbol 相关回归：201 passed。
- 全量 `pytest tests -q`：见 CHECKLIST。
- 门禁：见 CHECKLIST。

## 4. 边界

- 未改 `_ensure_symbol_contract` 与 `_symbol_slice_repair`。
- 未覆盖 stage 级 Review 修复合并（`_extract_valid_repair_files` 已做语法校验）。
