---
id: arc-stage10-scoped-contract-gate-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-11-29
depends: [arc-stage10-scoped-contract-gate-IMPLEMENTATION]
upstream: arc-stage10-scoped-contract-gate-IMPLEMENTATION
---

# 检查表：晚写入校验的作用域（P-234）

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 继承缺陷不阻断 | 坏 data.py 下 main.py 补丁写盘成功、`llm.calls == []` | ✅（`test_preexisting_broken_module_does_not_block`） |
| C-2 | 新语法错仍拦 | 候选把 main.py 改坏 → 报错；不误报 data.py | ✅（`test_new_syntax_error_is_reported`） |
| C-3 | 新丢符号仍拦 | `missing(after) - missing(before)` 非空即报 | ✅（`test_new_missing_symbol_is_reported`） |
| C-4 | 部分改善不算回归 | 补齐一个符号 → 无问题 | ✅（`test_partial_symbol_improvement_is_not_a_regression`） |
| C-5 | 按文件接受 | 只修好 main.py → 写盘，data.py 保留，trace `partially_repaired` | ✅（`test_partial_symbol_repair_is_kept`） |
| C-6 | 对齐重生成只拦新缺陷 | `_new_contract_issues(_before, files, _bp)` | ✅（读码 #L2602） |
| C-7 | 出口门强度不变 | 证据门仍要求全部声明文件与符号 | ✅（未改 `codegen_evidence`） |
| C-8 | 回归 | 六套定向 **138 passed**；全量 `pytest tests` **4268 passed / 6 failed**（6 项均为环境类） | ✅ |
| C-9 | 运行 R 对照 | attempt 1/2 浪费 5 h 21 min；attempt 3 DONE 36769.3 s（`ok=true`） | ✅（现场读数） |
