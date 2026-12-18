---
id: arc-stage10-syntax-recovery-CHECKLIST
type: design
version: 1.2
status: accepted
date: 2026-12-17
depends: [arc-stage10-syntax-recovery-IMPLEMENTATION]
upstream: arc-stage10-syntax-recovery-IMPLEMENTATION
---

# 验收清单：生成期语法故障恢复 P-A（S-2 / S-1 / S-3）+ P-B（S-4 / S-5）

> **Spec 步骤**: Step 7-8, Step 10。逐项绑定 E1 证据。
> **Feature**: arc-stage10-syntax-recovery（P-386 P-A 验收 + P-387 P-B 验收）
> **修订**: v1.1（2026-12-17，异构复核修复 R-1/R-2/R-3 后补 C-16/C-17 与读数）；v1.2（2026-12-17，P-387 实施 P-B：补 §6 S-4/S-5 验收、行为变化与读数）

## 1. 功能验收

| # | 验收项 | 证据 | 结论 |
|---|---|---|---|
| C-1 | 错位 `from __future__` 在 docstring 之后被 hoist 到首个代码 import 之前，compile 通过，moved_linenos 记录原行号 | `test_misplaced_future_is_moved_after_docstring` | ✅ |
| C-2 | 多条错位 future 保持相对顺序，且排在前置合法 future 之后 | `test_multiple_misplaced_futures_keep_relative_order` | ✅ |
| C-3 | 无 docstring 时 hoist 插入点位于前导注释/空行之后、首个代码行之前 | `test_insertion_without_docstring_respects_leading_comments` | ✅ |
| C-4 | 非 future 行（含缩进、行内注释）逐行保留 | `test_non_future_lines_are_preserved` | ✅ |
| C-5 | 对已修复代码再次调用 hoist 幂等（同产物、moved=[]） | `test_idempotent_on_already_fixed_code` | ✅ |
| C-6 | 其它 SyntaxError、合法代码、多行 future、分号同行 future、`import __future__` 均原样返回 | `test_other_syntax_error_is_left_untouched`、`test_valid_code_is_left_untouched`、`test_multiline_future_import_is_not_hoisted`、`test_semicolon_future_import_is_not_hoisted`、`test_import_dunder_future_module_is_not_touched` | ✅ |
| C-7 | 触发消息与运行时 `compile()` 一致 | `test_trigger_message_matches_python_runtime` | ✅ |
| C-8 | 生成期错位 future 由 hoist 恢复，不触发修复调用，`syntax_hoist` 记录 moved_lines 与 before/after digest，步骤正常 done | `test_hoist_recovers_without_repair_call` | ✅ |
| C-9 | 不可 hoist 的语法错误触发 1 轮修复：用户提示含文件/行号/错误消息与完整重发要求；修复成功后 `syntax_repairs`/`attempt_ledger(phase=syntax_repair)` 留痕 | `test_repair_round_fixes_non_hoistable_syntax_error` | ✅ |
| C-10 | 修复回复在预算 <32768 时被截断会升级一次到 32768 并接受有效回复 | `test_repair_truncated_escalates_to_32768` | ✅ |
| C-11 | 修复失败仍保持 `ModuleExtractionError(reason="syntax_error")` fail-fast 与失败步骤记录 | `test_failed_repair_keeps_fail_fast_semantics` | ✅ |
| C-12 | 32768 仍截断的修复回复被拒收（不因截断而接受不完整代码） | `test_truncated_repair_at_32768_is_rejected` | ✅ |
| C-13 | 修复回复丢失声明符号/违反契约时被拒收，不写盘并保持 syntax_error fail-fast | `test_repair_reply_missing_declared_symbol_is_rejected` | ✅ |
| C-14 | 关闭开关：`SYNTAX_REPAIR_ROUNDS=0` 不发修复调用；`SYNTAX_HOIST_ENABLED=False` 时错位 future 回落修复路径 | `test_repair_disabled_rounds_zero_keeps_old_behaviour`、`test_hoist_disabled_falls_through_to_repair` | ✅ |
| C-15 | `generate_single_file` 含第 20 条 `FUTURE IMPORTS` 规则且 P-381 的第 17-19 条仍在 | `test_generate_single_file_has_future_import_placement_rule`、`test_p381_prompt_rules_remain_present` | ✅ |
| C-16 | （复核 R-1）非标准空格 `from  __future__  import annotations` 错位时正常 hoist 且 compile 通过（非 future 行按 AST 行号集合比对） | `test_nonstandard_spacing_future_import_is_hoisted` | ✅ |
| C-17 | （复核 R-2）`SYNTAX_REPAIR_ROUNDS=2` 时按计数最多跑 2 轮，第 2 轮成功时 `attempt_ledger` 的 `round_no=2` | `test_repair_rounds_constant_counts_rounds` | ✅ |

## 2. 测试与回归

| 项 | 读数 |
|---|---|
| 新文件 `test_p386_syntax_recovery.py` | **23 passed**（1.35 s；复核修复后 +2）；红→绿记录：collection ImportError → 21 passed → 复核后 23 passed（见 IMPLEMENTATION §4） |
| 相关回归 1（16 文件） | **281 passed**（8.88 s；复核修复后） |
| 相关回归 2（3 文件） | **31 passed**（3.67 s；复核修复后） |
| 依赖 | 零新增第三方依赖 |

## 3. 与 DESIGN 的偏差（已回写 §9.2）

| # | 偏差 / 口径 | 处置 |
|---|---|---|
| V-1 | S-2 helper 自身复核固定错误消息/单行/无分号/compile 复验/非 future 行一致/幂等 | DESIGN §9.2；D-2 收口 |
| V-2 | S-1 修复验收含 `synthesize_constant_defaults` 与 `file_contract_violations`，截断回复一律拒收 | DESIGN §9.2；D-1 收口 |
| V-3 | 诊断以 `_codegen_diag` + `attempt_ledger` + 无 outputs 的 `syntax_repair` progress 行留痕，不落代码正文 | DESIGN §9.2；I-2 合规 |
| V-4 | S-3 规则编号 20（承接 P-381 17-19） | DESIGN §9.2；D-4 收口 |
| V-5 | 复核修复：R-1 非 future 行比对按 AST 行号集合；R-2 `SYNTAX_REPAIR_ROUNDS` 按计数循环；R-3 移除不可达递归幂等自检 | DESIGN §9.2；有 C-16/C-17 与幂等单测守住 |

## 4. 未覆盖与风险

| # | 事项 | 处置 |
|---|---|---|
| O-1 | S-4 异常路径显式 `exit_class="hard_contract"` 与重试分类未实施 | 留 P-B；届时同批补 S-5 诊断补齐与 `stage_verdict` attempt 数字排序 |
| O-2 | S-5 的 `module_failures.jsonl` syntax_error 明细未实施；本批语法失败只在 `_codegen_diag["module_failures"]` 记 line、仍不写明细文件 | 留 P-B（DESIGN §3.5 5-a） |
| O-3 | C 站现场验证未做 | 留 P-C：部署修复合入后重跑 Stage 10，核对 `syntax_hoist`/`syntax_repairs` 触发与否，并取 G-3/G-4 与 `evaluation_report.json` 数据 |
| O-4 | 修复回复路径不 hoist（按 DESIGN §3.2 边界） | 维持 `_valid_single_file`/`_extract_valid_repair_files` 的 P-268 拒收口径，不放宽既有修复验收 |

## 5. 回退确认

回退 IMPLEMENTATION §2 的 3 个文件改动（删除两个 helper/常量与 Phase 2 新块、删除 shared 规则 20、删除测试文件）即完全回退；无配置/schema/门禁变化。另可用 `SYNTAX_HOIST_ENABLED=False` / `SYNTAX_REPAIR_ROUNDS=0` 独立关闭两单元。

## 6. P-B 功能验收（S-4 / S-5，P-387）

| # | 验收项 | 证据 | 结论 |
|---|---|---|---|
| C-18 | `_exception_exit_class`：显式 `exit_class` 属性优先；`TimeoutError`/`ConnectionError`/瞬态客户端类名 → `infra`；未知/ValueError → `hard_contract` | `test_explicit_exception_exit_class_wins` | ✅ |
| C-19 | `TimeoutError` 在 `_call_with_retries` 中被重试，重试后成功返回 DONE | `test_timeout_exception_is_retried_then_succeeds` | ✅ |
| C-20 | `TimeoutError` 耗尽重试返回 FAILED、`exit_class="infra"`，`classify_results` → `RETRYABLE`(75) | `test_timeout_exception_exhausts_retries_as_infra` | ✅ |
| C-21 | `ModuleExtractionError` 不重试（仅 1 次调用），返回 `exit_class="hard_contract"`，`classify_results` → `DATA`(65)，`is_retryable(65)=False` | `test_module_extraction_error_is_not_retried` | ✅ |
| C-22 | 未知 `RuntimeError` 不重试且 `exit_class="hard_contract"` | `test_unknown_exception_is_hard_contract_and_not_retried` | ✅ |
| C-23 | Stage 10 wrapper 捕获 `ModuleExtractionError` → `StageResult(stage=CODE_GENERATION, status=FAILED, decision="retry", exit_class="hard_contract", error=...)`；其它异常继续上抛 | `test_stage10_wrapper_returns_hard_contract_for_module_extraction_error`、`test_stage10_wrapper_propagates_other_exceptions` | ✅ |
| C-24 | `stage_verdict` attempt 数字排序：`attempt-10.json` 胜过字典序更大的 `attempt-9.json` | `test_attempt_10_beats_attempt_9` | ✅ |
| C-25 | syntax_error 失败写 `module_failures.jsonl` 明细（`line`/`message`/`repair_attempted`/`hoisted`）并落盘 `codegen_diag.json` | `test_syntax_failure_writes_module_failures_detail_and_diag` | ✅ |
| C-26 | 成功 hoist 写 `codegen_diag.json`（moved_lines/before_digest/after_digest，不含代码正文） | `test_success_hoist_writes_codegen_diag_summary` | ✅ |
| C-27 | `_accept_repair_files` 用 `compile()` 拒收含错位 future 的修复回复（原因 `syntax_error: ... (line N)`），并接受合法 future | `test_accept_repair_files_rejects_misplaced_future_import`、`test_accept_repair_files_accepts_valid_future_import` | ✅ |

### 6.1 行为变化须知（D-3）

- **`ModuleExtractionError` 失败退出码 75→65**：显式 `exit_class="hard_contract"` → `classify_results` 映射 `DATA`/65（原错误文本兜底 `retryable`/75）；G1b supervisor `is_retryable(65)=False` **不再自动重启该 stage**，符合 P-247「确定性失败不整阶段重跑」意图，需在发布说明显式标注。
- **异常重试范围**：仅 `infra` 类（Timeout/Connection/瞬态客户端异常）按 `max_retries` 重试；未知异常保守 `hard_contract` 不重试；其它阶段正常返回 `StageResult` 路径与 `should_retry(None)` 兼容语义不变。

## 7. P-B 测试与回归读数（P-387）

| 项 | 读数 |
|---|---|
| 新文件 `test_p387_syntax_recovery_retry_diag.py` | **12 passed**（0.98 s） |
| 相关回归（20 文件） | **291 passed**（13.33 s） |
| 依赖/门禁 | 零新增第三方依赖；`exit_codes`/`RETRYABLE_EXIT_CLASSES`/gate_registry/门禁清单未改 |
| 全量测试 | `python -m pytest -q`：**5438 passed, 6 failed, 111 skipped**（311.26 s）；6 个失败均为本机环境相关且与 S-4/S-5 无关：`test_shell_hooks`（`WinError 193` 非 Win32 可执行）、4×`test_memory_system`（Keras 3 与 transformers 不兼容，缺 `tf-keras`）、`test_sentinel_script_is_valid_bash`（Git Bash 路径转义），均非本批引入 |

## 8. P-B 未覆盖与风险

| # | 事项 | 处置 |
|---|---|---|
| O-5 | C 站现场验证未做（P-C） | 部署 `~/arc-p387-src` 重跑 Stage 10，核对 `codegen_diag.json`、`module_failures.jsonl`、`stage_verdict.exit_class`、`attempt_summary.json`/退出码及 G-3/G-4/evaluation_report 数据 |
| O-6 | 瞬态异常名集合按类名匹配，未来新客户端异常类型可能漏判 | 漏判会落 `hard_contract`（保守不重试）；新增客户端时补 `_TRANSIENT_EXCEPTION_NAMES` |
| O-7 | `codegen_diag.json` 为新增诊断文件，旧编辑器/读者忽略即可 | 无 schema 破坏；旧 run 无该文件保持兼容 |

## 9. 回退确认（P-B）

按 DESIGN §10.4 回退：移除 wrapper `except ModuleExtractionError`、`_call_with_retries` 异常捕获与 `_exception_exit_class`、外层 except exit_class、`_attempts` 数字排序、`_accept_repair_files` compile 校验、`_write_codegen_diag_summary` 与 syntax_error `details` 传参、测试文件；无配置/schema/门禁变化。
