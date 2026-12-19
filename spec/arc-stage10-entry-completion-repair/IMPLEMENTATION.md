---
id: arc-stage10-entry-completion-repair-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-19
depends: [arc-stage10-entry-completion-repair-DESIGN, arc-stage10-entry-completion-repair-RESEARCH]
upstream: arc-stage10-entry-completion-repair-DESIGN
---

# 实施：Stage 10 生成期入口完整性早检与深修截断定向降级

> **Feature**: arc-stage10-entry-completion-repair（P-394 立项设计 → P-395 T1 小范围实施）
> **创建日期**: 2026-12-19
> **状态**: verified（P-395 实施完成，见 §7-§9）
> **Spec 步骤**: Step 5-6（实施文档与评审）；Step 9（TDD 实现）
> **基于设计**: [DESIGN.md](./DESIGN.md) §3-§4、§6
> **基于调研**: [RESEARCH.md](./RESEARCH.md) §3-§4、§6

---

## 1. 实施概述与边界

本实施把 P-394 设计的 S-1、S-2 在 T1 批 P-395 落地，顺序 **T1-a S-1 → T1-b S-2**：

| 阶段 | 单元 | 文件 | 目标 |
|---|---|---|---|
| T1-a | S-1 生成期入口完整性早检 | [code_agent.py](../../researchclaw/pipeline/code_agent.py) | Phase 2 单文件在 syntax/契约修复后、`file_smoke` 与写入 `generated_files` 前复用 P-262 `check_entry_completeness`；命中做至多 1 轮单文件定向修复并严格验收；写 `codegen_diag["entry_completeness"]`；失败保留原文件，由 P-262 终局 `entry_contract` 裁决；独立回退常量 |
| T1-b | S-2 deep repair 截断后定向单文件降级 | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) | `project_repair` 回复被 P-375 判截断/无效（`repaired={}`）时不立即 `break`；按入口完整性优先提取 ≤2 个已知 `.py` 文件，逐个单文件定向修复；候选沿用 P-375/compile/契约/完整性检查与 P-384 事务预验；写 `deep_repair_targeted` trace；独立回退常量 |

**边界**：零新增第三方依赖；不改 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/pre-commit/CI；不改 P-262 判据/文案/终局门、P-375 整回复拒绝、P-384 事务与 no_progress 判据、P-386/P-387 语法恢复、P-388 截断阶梯与 smoke、P-389/P-391/P-393 既有语义；不全局增加 deep repair 轮数或输出预算；不从截断的项目级回复中提取部分文件；不自动 AST 合成 `return`。

## 2. 任务拆解与实施顺序

1. **T1-a（S-1）**：在 [test_p395_entry_completion_repair.py](../../tests/test_p395_entry_completion_repair.py) 建立 S-1 用例（早检修复、截断拒绝、完整但无 return 拒绝、回退开关、diag 摘要落盘）→ 改 `code_agent.py` 常量、诊断键与 Phase 2 单文件早检块 → 新测试全绿。
2. **T1-b（S-2）**：建立 S-2 用例（目标优先级/cap、未知与空文件过滤、prompt 单文件规则、源码接线、完整单文件接受写盘、截断拒绝、preflight 回归回滚、回退开关）→ 加 `_code_generation.py` 常量/正则/helpers、`promote_main` 透传与 deep repair fallback 接线 → 新测试全绿。
3. **回归**：`test_p395_entry_completion_repair.py` + `test_entry_completeness.py` + P-375/P-384/P-386/P-387/P-388/P-391/P-393 定向回归 → 全量 pytest（既有 6 项环境性失败基线不增）。
4. **Step 10**：CHECKLIST 回填、session/PROGRESS/派生视图刷新与全门禁自检；C 站现场复验留待后续批次安排（见 §10）。

## 3. 改动清单

| 文件 | 改动类型 | 说明 |
|---|---|---|
| `researchclaw/pipeline/code_agent.py` | 改 | 新增 `ENTRY_COMPLETENESS_GUARD_ENABLED=True`、`ENTRY_COMPLETENESS_REPAIR_ROUNDS=1`（L128-129）；`CODEGEN_DIAG_KEYS` 与 `_write_codegen_diag_summary` 可选键增加 `entry_completeness`（L167、L2141）；Phase 2 `_phase2_sequential_generate` 在 syntax 处理块后、`_file_smoke_check` 前新增入口完整性早检与 1 轮单文件定向修复块（L3161-3310） |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 改 | 新增 `PROJECT_REPAIR_FALLBACK_ENABLED=True`、`PROJECT_REPAIR_TARGETED_MAX_FILES=2`、`_ISSUE_FILE_RE`（L212-215）；`_extract_mergeable_repair_files` 增加可选 `promote_main=True` 并透传 `_extract_valid_repair_files`（L601-626）；新增 `_is_entry_completeness_issue_text`/`_deep_repair_target_files`/`_deep_repair_target_issues`/`_deep_repair_targeted_prompt`/`_repair_usage`/`_run_deep_repair_targeted_fallback`/`_deep_repair_next_issues`（L629-910）；deep repair 循环 `if not repaired:` 分支接入定向降级与共享 recompute（L4573-4642；正常项目级路径复用 `_deep_repair_next_issues` L4700-4707） |
| `tests/test_p395_entry_completion_repair.py` | 新增 | 13 个用例（S-1 5 例、S-2 8 例），覆盖 DESIGN §6.2 红→绿清单与回退开关 |
| `spec/arc-stage10-entry-completion-repair/{IMPLEMENTATION,CHECKLIST}.md` | 新增 | Step 5-7/10 实施文档与验收回填 |
| `docs/PROGRESS.md` / `docs/CONSOLE.md` / `docs/REPO_STATS.md` | 改 | P-395 登记与派生视图刷新 |

## 4. 接口与实现细节

### 4.1 S-1 生成期入口完整性早检与单文件定向修复（code_agent.py）

- **常量与诊断键**：
  ```python
  ENTRY_COMPLETENESS_GUARD_ENABLED = True
  ENTRY_COMPLETENESS_REPAIR_ROUNDS = 1
  # CODEGEN_DIAG_KEYS / _write_codegen_diag_summary 可选键: "entry_completeness"
  ```
- **时序与延迟导入**：块位于 Phase 2 单文件 syntax_error 处理完成后、`self._file_smoke_check(...)` 之前（因此也在 `generated_files[file_name] = code` 之前）；在开关开启时延迟 `from researchclaw.pipeline.integration_probe import check_entry_completeness as _check_entry_completeness`，避免模块级循环导入，复用 P-262 判据与文案。
- **命中与诊断**：`_entry_issues = _check_entry_completeness({file_name: code})` 非空时，向 `self._codegen_diag["entry_completeness"]` 追加记录：
  `{file, detected: list(issue), repair_attempted, repaired, budget_tokens, truncated, response_chars}`；日志/事件只记录文件名与截断摘要（`issue[:120]`），不落代码正文；修复调用异常时额外记 `error: <ExceptionType>` 并退出本轮，保留原文件。
- **定向修复轮次**：至多 `ENTRY_COMPLETENESS_REPAIR_ROUNDS=1` 轮；以当前 `sp.user` 追加 `INCOMPLETE ENTRY:` 区块，列出 P-262 issue 行，要求重发完整 `file_name`、保留全部声明符号/行为，并明确 data entry（如 `get_dataset`）必须执行 `return` 返回含 `'X'`（2-D，T>=64 行）与 `'y_next'`（长度 T）的 mapping；调用 `self._chat(sp.system, _entry_user, max_tokens=budget, **_extra_kwargs)`。
- **预算与诊断**：沿用 P-386 策略：首呼 `budget`；若响应 `truncated` 或 `finish_reason == "length"` 且 `budget < 32768`，以 `max_tokens=32768` 再呼一次；记录 `codegen_diag["ladder_history"]` 行（`label=f"{file_name}:entry_completeness_repair"`、`role="repair"`、`start/rungs/budget/truncated_count/calls/elapsed_sec`）；`entry_completeness` 记录更新为最终 `budget_tokens`/`truncated`/`response_chars`。
- **候选验收（全部满足才接受）**：未截断；`_extract_single_file_code(resp.content, file_name)` 非空；`synthesize_constant_defaults(blueprint, file_name, code, missing_symbols(...))` 后 `_syntax_error(code2, file_name) is None`、`file_contract_violations(blueprint, file_name, code2)` 为空、`check_entry_completeness({file_name: code2}) == []`。
- **接受/拒绝**：接受时 `code = code2`、`resp = _ec_resp`、diag `repaired=true`、`attempt_ledger.record(stage_dir, round_no=_ec_round, phase="entry_completeness_repair", files=(file_name,), issues=tuple(_entry_issues), outcome="repaired")`，并记录事件后 `break`，继续既有 `_file_smoke_check`/写入流程；拒绝时保留原 `code`/`resp`，轮次用尽后 warning 并记录事件，不 raise 新异常、不改退出类；P-262 终局 `entry_contract` 仍为权威裁决。
- **回退**：`ENTRY_COMPLETENESS_GUARD_ENABLED=False` 时整块跳过：不导入/调用 `check_entry_completeness`、不增加 LLM 调用、不写 `entry_completeness` diag 与 `ladder_history` 新行，行为与 P-388/P-393 基线一致。

### 4.2 S-2 deep repair 项目级回复截断后的定向单文件降级（_code_generation.py）

- **常量与文件解析**：
  ```python
  PROJECT_REPAIR_FALLBACK_ENABLED = True
  PROJECT_REPAIR_TARGETED_MAX_FILES = 2
  _ISSUE_FILE_RE = re.compile(r"([A-Za-z0-9_]+\.py)")
  ```
- **目标提取与优先级**：`_deep_repair_target_files(issues, files)` 仅保留 `files` 中非空 `.py` 文件；按 issue 文案中的 `.py` basename 匹配；`_is_entry_completeness_issue_text` 识别 `has no return` / `data entry` / `data_entry` / `incomplete generated entry`，命中文件进入口优先桶，其余按 issue 顺序；合并去重后按 `PROJECT_REPAIR_TARGETED_MAX_FILES` 截断；无匹配返回 `[]`。`_deep_repair_target_issues(target, issues)` 仅保留提及该 target 的 issue 行。
- **单文件 prompt**：`_deep_repair_targeted_prompt(target, issues, source)` 明确 `SINGLE-FILE CRITICAL REPAIR: {target}`、仅修 target、用 ` ```filename:{target}` 返回完整文件、保留所有声明符号/行为、不得中途停在函数/语句/注释、data entry 必须 `return` mapping；`source` 由 `CodeAgent._format_files({target: working[target]}, keep_full={target}, budget=80000)` 生成（只含目标文件）；调用 `_request_repair_response(llm, system_prompt, prompt, max_tokens=max(16384, int(code_max_tokens)))`，沿用 P-300 续写策略。
- **候选提取与拒绝判据**：`_repair_reply_is_truncated(resp)` 为真 → `truncated`；否则 `_extract_mergeable_repair_files(content, {target}, resp, promote_main=False)` 提取，空 → `no_valid_file`；与当前文件完全相同 → `no_change`；`check_entry_completeness({target: candidate})` 非空 → `completeness_failed`；`blueprint is not None and file_contract_violations(blueprint, target, candidate)` → `contract_regression`；`_merge_repair_files(working, {target: candidate})` 后 target 取值不等于 candidate → `contract_regression`。
- **事务预验与写盘**：候选通过前置检查后，按 P-384 事务执行：
  `snapshot_round(working, validate_stage10_candidate(working, blueprint, metric, exp_dir=exp_dir), round_no=round_no)` → `merged` 上重算 `validate_stage10_candidate` → `evaluate_round(deep_round, merged, after_issues)`；拒绝则 `working = deep_round.restore()` 并记 `reject_reason="preflight_regression"`；接受则 `working = merged` 并调用 `granted_write_files(stage_dir, exp_dir, working, attempt=grant_attempt)`，记入 `accepted_targets`。
- **trace 记录**：无论成功/失败/异常均追加 `repair_trace.jsonl` 行，`phase="deep_repair_targeted"`、`file=target`、`attempt=round_no`、`max_attempts=2`、`reason=trigger_reason`（`project_repair_truncated` 或 `project_repair_no_valid_file`）、`error_summary=""`（接受）或拒绝原因/异常类型、`accepted=[target]` 或 `[]`、`rejected=[]` 或 `[target]`、`prompt`/`response` 原始文本（由既有 `repair_trace.record` 摘要化/落盘）、`model`、`truncated`；`extra` 平铺追加 `round`、`trigger_reason`、`reject_reason`、`target_issues`（问题条数）、`usage`（`prompt_tokens`/`completion_tokens`/`total_tokens`/`finish_reason`，不含代码正文）。任一 target 调用抛异常时记 `reject_reason="exception"` 并继续下一个 target，不拖垮其余目标。
- **deep repair 循环接线**：项目级 `repaired` 为空时：若 `PROJECT_REPAIR_FALLBACK_ENABLED=False` 直接恢复原 `break`（无提取、无定向调用、无新 trace）；否则取 `_deep_repair_target_files(_issues, files)`，空则 `break`；调用 `_run_deep_repair_targeted_fallback(..., trigger_reason="project_repair_truncated" if _repair_truncated else "project_repair_no_valid_file", targets=_fallback_targets)`；`_targeted_accepted` 为空则 `break`；有接受则日志记录、对 `files` 重算 `validate_stage10_candidate` 喂给既有 `_deep_no_progress.observe(issue_digest(...))`（stalled 记 `repair_stalled` 并 `break`），再调用共享 `_deep_repair_next_issues(files, baseline=_baseline, blueprint=blueprint_for_symbols)` 更新 `fixed/remaining/_issues/_late_issues`，输出既有修复统计与 complexity warning；`not _issues` 或 `fixed == 0 and not _late_issues` 时 `break`，否则 `continue` 进入原 `for _round in range(1, 3)` 下一轮（总轮数仍为 2）。
- **共享 recompute**：`_deep_repair_next_issues(files, *, baseline, blueprint)` 依次执行 `deep_validate_files`、`check_entry_completeness`、`_deep_repair_counts`、`_critical_deep`、`check_symbol_contract`、`import_resolution_issues`、`_data_entry_return_issues`，返回 `(fixed, remaining, issues, late_issues)`；项目级正常合并路径与定向降级路径共用，保证与改造前 recompute 等价。
- **回退**：`PROJECT_REPAIR_FALLBACK_ENABLED=False` 时 helper 立即返回原 `files, []`，循环在 `not repaired` 后直接 `break`；既有 `project_repair` trace 与 P-375 整回复拒绝不变。

### 4.3 `_extract_mergeable_repair_files` 的 `promote_main` 透传

`_extract_mergeable_repair_files(content, known_files, resp, *, promote_main=True)` 新增可选关键字参数，透传给 `_extract_valid_repair_files(content, known_files, promote_main=promote_main)`。S-2 定向降级固定传 `promote_main=False`，遵循 P-267：单文件 `data.py` 不得被提升重命名为 `main.py` 再被入口契约拒绝；`known_files={target}` 内的 `filename:target` 围栏正常提取。既有项目级/探针/其他调用不传该参数，默认 `True` 保持原行为。

## 5. 测试设计

新增 [tests/test_p395_entry_completion_repair.py](../../tests/test_p395_entry_completion_repair.py)，共 13 个用例：

| 组 | 用例 | 对齐 DESIGN §6.2 | 断言要点 |
|---|---|---|---|
| S-1 | `test_truncated_entry_is_repaired_before_next_file` | `test_single_file_truncated_data_entry_triggers_early_repair` | `data.py` 生成后立即 1 次定向调用并接受完整回复；`get_dataset` 有 return；diag `repaired=true`；后续文件生成前已修复 |
| S-1 | `test_truncated_repair_reply_is_rejected_and_original_kept` | `test_single_file_entry_completeness_repair_rejects_truncated_reply` | 修复回复 `truncated=True` 时预算升 32768 重试，仍截断则保留原 code、diag `repaired=false`，不抛新异常 |
| S-1 | `test_complete_repair_without_return_is_rejected` | 同上的完整性拒绝分支 | 未截断但 `_extract_single_file_code` 后仍无 return 的候选被拒绝，保留原文件 |
| S-1 | `test_rollback_flag_restores_legacy_single_call` | `test_single_file_entry_completeness_guard_rollback` | `ENTRY_COMPLETENESS_GUARD_ENABLED=False` 时无额外调用、无 `entry_completeness` diag |
| S-1 | `test_diag_key_is_persisted_in_summary` | DESIGN §3.1 诊断落盘 | `CodeAgent._write_codegen_diag_summary` 保留 `entry_completeness` 键 |
| S-2 | `test_target_files_prioritize_entry_and_respect_cap` | `test_deep_repair_targeted_priority_and_cap` | 入口完整性文件优先，其余按 issue 顺序，去重封顶 2 |
| S-2 | `test_target_files_ignore_unknown_and_empty` | DESIGN §3.2 目标提取约束 | 未知/空文件被忽略，无目标返回 `[]` |
| S-2 | `test_targeted_prompt_is_single_file_and_states_entry_rule` | DESIGN §3.2 单文件 prompt | prompt 仅含 target 源、明确完整文件与 data entry return 规则 |
| S-2 | `test_deep_repair_truncated_project_uses_targeted_fallback` | `test_deep_repair_project_truncated_falls_back_to_targeted_single_file` | 源码接线：`PROJECT_REPAIR_FALLBACK_ENABLED`、`_deep_repair_target_files`、`_run_deep_repair_targeted_fallback`、`project_repair_truncated`/`project_repair_no_valid_file`、`continue` 与原 `break` 回退 |
| S-2 | `test_fallback_accepts_complete_single_file_and_writes` | 同上的 helper 端到端 | 单文件完整回复接受、preflight 通过、调用 `granted_write_files`、trace `accepted=[data.py]`/`reject_reason=""`/`usage` |
| S-2 | `test_fallback_rejects_truncated_single_file_reply` | `test_deep_repair_targeted_never_merges_truncated_project_reply` | 截断单文件回复被拒、`files` 不变、不写盘、trace `reject_reason="truncated"` |
| S-2 | `test_fallback_preflight_regression_rolls_back` | `test_deep_repair_targeted_preflight_regression_rolls_back` | `evaluate_round` 拒绝时回滚 `files`、不写盘、trace `reject_reason="preflight_regression"` |
| S-2 | `test_fallback_rollback_flag_disables_targeted_call` | `test_deep_repair_targeted_rollback_flag_restores_break` | `PROJECT_REPAIR_FALLBACK_ENABLED=False` 时 helper 零调用零 trace、返回原 files |

> 注：S-1 测试的截断样本使用语法合法函数体（`x = 1` 后接注释停在函数体内）模拟 C-17 语义截断；纯注释空函数体会触发 `SyntaxError`，属 P-386/P-387 语法路径，不在本单元范围。

## 6. 诊断与观测

- `codegen_diag.json`：新增 `entry_completeness`（列表，每次命中一条，字段见 §4.1），并在 summary 可选键中保留；`ladder_history` 增加 `{file}:entry_completeness_repair` 行；未命中时不产生任何记录。
- `repair_trace.jsonl`：新增 `phase="deep_repair_targeted"` 行；`extra` 字段由 `repair_trace.record` 平铺到 JSON 顶层（读作 `row["reject_reason"]`、`row["trigger_reason"]`、`row["usage"]`），不改既有 `phase="project_repair"` 行格式与读取方。
- 不新增独立报告文件；不写代码正文到事件日志（trace 的 `prompt`/`response` 沿用既有 `repair_trace` 持久化/摘要规则）。

## 7. 偏差登记（D-1..D-5）

| 编号 | 偏差 / 实施选择 | 原因与影响 | 对账 |
|---|---|---|---|
| D-1 | `_extract_mergeable_repair_files` 新增可选 `promote_main=True` 关键字并透传给 `_extract_valid_repair_files`；S-2 fallback 传 `promote_main=False` | `_extract_multi_file_blocks` 默认会把单文件块 promote 成 `main.py`，导致单文件 `data.py` 定向修复被入口契约拒绝（`no_valid_file`）；透传后保持 P-267“不重命名其他文件”的语义，既有调用默认不变 | 兼容 P-267/P-375；新增 S-2 接受/回滚测试覆盖 |
| D-2 | S-1 修复调用使用 `self._chat`（非 `_chat_with_ladder`），截断且 `budget < 32768` 时同轮升 32768 再呼一次；额外写 `ladder_history` 行与 `attempt_ledger` 记录 | 与 DESIGN §3.1 预算策略一致；`ladder_history`/`attempt_ledger` 便于观测但不改变既有 `_chat_with_ladder` 策略；`response_chars` 记最终响应长度 | DESIGN §3.1/§4 回退矩阵；`ENTRY_COMPLETENESS_GUARD_ENABLED=False` 无额外调用/记录 |
| D-3 | S-1 `INCOMPLETE ENTRY` prompt 使用泛化 `such as get_dataset`，未固定写入 `[data.py]` 示例文案；P-262 issue 原文逐行附上 | 适配任意 data entry 文件名/函数名（`get_dataset`/`load_dataset`/后缀等），同时保留实际 issue 文本作为错误反馈；不改 P-262 判据/文案 | DESIGN §3.1 行为第 2 步（要求明确错误并重发完整文件） |
| D-4 | S-2 对每个 target 都执行 `check_entry_completeness` 复验（不仅限入口 issue 文件），并将 recompute 抽为共享 `_deep_repair_next_issues` | P-262 检查对非 data entry 文件返回空，不引入误拒；共享 recompute 保证项目级正常路径与降级路径行为等价，减少重复代码 | 定向回归 P-375/P-384/P-386/P-393 通过；无 P-262 语义变化 |
| D-5 | S-2 主循环接线以源码断言 + `_run_deep_repair_targeted_fallback` helper 端到端用例覆盖，未构造完整 `_execute_code_generation_impl` 巨型 stage 夹具 | 沿用既有 P-393 的测试策略（生命周期/大流程用源码接线 + 纯 helper/子函数单测），避免脆弱重型夹具；循环逻辑与事务 helper 均已直接验证 | 见 §5 测试清单与 CHECKLIST §5 读数；C 站现场复验计划见 §10 |

## 8. 红线检查

| 红线 | 结果 |
|---|---|
| 零新增第三方依赖 | 仅使用 stdlib `re`/`json` 等与仓内既有模块；未改依赖清单 |
| 不改退出码/门禁/CI/pre-commit | `exit_codes.py`、`RETRYABLE_EXIT_CLASSES`、`gate_registry`、pre-commit、CI 均未触碰 |
| 不改 P-262 判据与终局门 | 仅复用 `check_entry_completeness`；`entry_contract` 与 `hard_contract` 退出类不变 |
| 不改 P-375/P-384/P-386/P-387/P-388/P-389/P-391/P-393 语义 | P-375 整回复拒绝仍生效；P-384 事务/`NoProgressTracker` 原样调用；P-386/P-387 语法路径不变；P-388 smoke 不变；P-393 三常量及语义不变 |
| 保留既有 dirty/untracked 未触碰 | 未改 `patch_edit.py`、`spec/arc-eval-scenario-guardrails/RESEARCH.md`、`tests/test_p377_repair_surface_guards.py` 及 `arc-p*.tgz`、历史日志 |
| 不 commit/push | 本批仅落盘与门禁自检，提交/推送等待用户明确指令 |

## 9. 约束对账

| 约束 | 对账结果 |
|---|---|
| P-262 | 判据/文案/终局门不变；S-1 在 Phase 2 早检复用，修复失败保留原文件，终局裁决不变 |
| P-375 | 整回复拒绝语义不变；S-1 候选与 S-2 单文件候选均拒绝 `truncated`/`finish_reason=length`；不从项目级截断回复抢救部分文件 |
| P-384 | `snapshot_round`/`validate_stage10_candidate`/`evaluate_round`/`granted_write_files`/`_deep_no_progress` 原样调用；不新增预验判据 |
| P-386/P-387 | S-1 位于 syntax_error 处理块之后，不改变 future hoist/语法修复/`syntax_error` 早失败路径 |
| P-388 | 不改变 `_chat_with_ladder` 截断定义与 `_file_smoke_check`；S-1 位于 smoke 之前 |
| P-393 | 不改 `BLUEPRINT_DETAIL_GUARD_ENABLED`/`DATA_ENTRY_CANONICAL_GUARD_ENABLED`/`PROBE_REPAIR_RESILIENCE_ENABLED` 与相关逻辑；本批仅新增两个独立开关 |
| 零新增依赖/不改门禁退出码 | 见 §8 红线检查 |

## 10. 后续事项

- 按 P-394 DESIGN §7 建议，P-395 完成后可安排下一批 C 站现场复验，验证：Phase 2 是否在生成 `data.py` 时即识别并修复 `get_dataset` 无 return；若项目级 deep repair 仍被截断，是否进入单文件定向降级并越过 `entry_contract` 进入 probe 路径。
- C-18 现场复验已于 2026-12-19 执行（见 §11）；S-2 现场生效，S-1 未触发，新失败链移交 P-396。

## 11. C-18 现场复验记录（2026-12-19）

- **部署与运行**：C 站 `<C-STATION-HOST>`，部署 `~/arc-p395-src`（`origin/main` commit `acf9000`，含 P-395），复制 `p393-onsite-stage10` 的 stage-01..09 基线并清理 stage-10 后启动 `p395-onsite-stage10`；耗时 `7657.4 s`，tokens `51,859,701`，`exit_class=probe_contract`，最终错误 `integration probe failed: data_entry: get_dataset: AttributeError: '_ProbeConfig' object has no attribute 'seed'`。
- **S-1 现场表现**：生成 `data.py` 含 `return`，`check_entry_completeness` 未命中，`codegen_diag.json` 无 `entry_completeness` 键；属于未触发而非失效。
- **S-2 现场表现**：deep quality 触发项目级 `project_repair`，响应 `finish_reason=length`/`truncated=true` 被 P-375 整回复拒绝；`repair_trace.jsonl` 记录 `phase="deep_repair_targeted"`, `round=1`, `max_attempts=2`, `reason="project_repair_truncated"`, `accepted=["models.py"]`，日志 `targeted single-file repair accepted models.py` 与 `project reply unusable; targeted fallback accepted 1 file(s): models.py`；P-395 S-2 与 P-384 事务/P-375 截断拒绝按设计工作。
- **新失败链**：`agent_runs/attempt_001/data.py`（7089B，使用 `getattr(config, "T", 512)` 等，与 blueprint/`ExperimentConfig` 兼容）在 Review 第 1 轮后被改为 4985B 错误版本（`config.n_points`/`config.cal_fraction`/`config.changepoint_tolerance`，blueprint 与 `ExperimentConfig` 均未定义）；`late_rewrite_guard.json` 仅拒绝 `main.py`/`models.py`/后续 `data.py` 二次改写，未拦截首次错误 `data.py` 改写；Review 后 revalidation sandbox 在 `data.py:35` 报 `AttributeError: 'ExperimentConfig' object has no attribute 'n_points'`，exec-fix 候选连续因语法/符号回退被拒，循环耗尽后 `CodeAgent.generate()` 仍记录 `score=1.00`。
- **探针与修复**：`integration_probe.py` 的 `_find_config()` 只查找 `Config`，而 `config.py` 定义类名为 `ExperimentConfig`，返回 `None`；`_ProbeConfig(None)` 只带 `REDUCED` 属性，缺 `seed`，掩盖真实 `n_points` 字段缺失。probe repair round 1/3 通过 `_probe_symbol_repair` 仅替换 `get_dataset`，候选在预验中 `import_modules=true`、`data:get_dataset=true`，但 `dataset_shape` 失败 `AssertionError: X must be 2-D, got shape ()`，以 `no_progress` 拒绝回滚；随后以原 `probe_contract` 失败。
- **后续**：根因/机制缺口与三单元设计（探针配置发现、配置属性跨文件契约守卫、Review 后 exec-fix 失败回滚/score 收敛）见 P-396 `spec/arc-stage10-config-contract-and-probe-config/`；P-395 代码与测试无需回退。
