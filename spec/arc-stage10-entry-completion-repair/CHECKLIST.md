---
id: arc-stage10-entry-completion-repair-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-19
depends: [arc-stage10-entry-completion-repair-IMPLEMENTATION]
upstream: arc-stage10-entry-completion-repair-IMPLEMENTATION
---

# 验收清单：Stage 10 生成期入口完整性早检与深修截断定向降级

> **Feature**: arc-stage10-entry-completion-repair（P-394 设计 → P-395 T1 小范围实施）
> **创建日期**: 2026-12-19
> **状态**: accepted（P-395 实施完成；Step 10 验收与门禁读数见 §5-§7）
> **Spec 步骤**: Step 7（验收清单）→ Step 8（一致性 Review）→ Step 9（TDD）→ Step 10（审查验收）
> **基于设计**: [DESIGN.md](./DESIGN.md) §3-§6
> **基于实施**: [IMPLEMENTATION.md](./IMPLEMENTATION.md) §4-§9

> **状态约定**：本版按 P-394 设计测试清单建立；P-395 完成 Step 9/10 后回填状态、证据与偏差。

---

## 1. 功能验收清单（S-1..S-2）

### 1.1 S-1 生成期入口完整性早检与单文件定向修复

- [x] **C-1 Phase 2 单文件早检触发与单轮定向修复接受**
  - DoR：Phase 2 生成 `data.py` 后不调用 `check_entry_completeness`，无定向修复；后续文件继续生成。
  - DoD：syntax/契约修复后、`_file_smoke_check` 与写入 `generated_files` 前调用 P-262 `check_entry_completeness`；命中时对当前文件发起至多 `ENTRY_COMPLETENESS_REPAIR_ROUNDS=1` 轮定向修复；完整候选经未截断+抽取非空+`synthesize_constant_defaults` 后 compile/契约/完整性复验全部通过后接受，`get_dataset` 有 `return`，diag `repaired=true`，且在下一文件生成前生效。
  - 证据：`tests/test_p395_entry_completion_repair.py::TestS1EntryCompletenessEarlyRepair::test_truncated_entry_is_repaired_before_next_file`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.1
- [x] **C-2 截断修复回复预算升级、拒绝与保留原文件**
  - DoR：无入口完整性修复路径。
  - DoD：修复请求首呼 `budget`；`truncated`/`finish_reason=="length"` 且 `budget < 32768` 时以 32768 再呼一次并记 `ladder_history`；仍截断则拒绝候选、保留原 code、diag `repaired=false`，不抛出原路径外异常；P-262 终局 `entry_contract` 仍为权威。
  - 证据：`TestS1EntryCompletenessEarlyRepair::test_truncated_repair_reply_is_rejected_and_original_kept`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.1
- [x] **C-3 未截断但完整性/契约不合格候选拒绝**
  - DoR：无修复候选验收。
  - DoD：未截断但 `_extract_single_file_code` 后 `check_entry_completeness` 仍非空、或 compile/契约回归的候选不被接受，`code`/`resp` 保持原值，diag `repaired=false`。
  - 证据：`TestS1EntryCompletenessEarlyRepair::test_complete_repair_without_return_is_rejected`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.1
- [x] **C-4 回退开关恢复基线**
  - DoR：无回退开关。
  - DoD：`ENTRY_COMPLETENESS_GUARD_ENABLED=False` 时不导入/调用 `check_entry_completeness`、无额外 LLM 调用、无 `entry_completeness` diag 与 `ladder_history` 新行，行为与 P-388/P-393 基线一致（仅原单文件生成调用）。
  - 证据：`TestS1EntryCompletenessEarlyRepair::test_rollback_flag_restores_legacy_single_call`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.1
- [x] **C-5 诊断落盘与 summary 可选键**
  - DoR：`CODEGEN_DIAG_KEYS`/summary 可选键无 `entry_completeness`。
  - DoD：`codegen_diag["entry_completeness"]` 记录 `file/detected/repair_attempted/repaired/budget_tokens/truncated/response_chars`（异常加 `error` 类型名），`CodeAgent._write_codegen_diag_summary` 保留该键；日志不含代码正文。
  - 证据：`TestS1EntryCompletenessEarlyRepair::test_diag_key_is_persisted_in_summary`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.1/§6

### 1.2 S-2 deep repair 项目级回复截断后的定向单文件降级

- [x] **C-6 目标提取、入口优先与上限**
  - DoR：deep repair 无 issue→文件目标提取/优先级/上限。
  - DoD：`_deep_repair_target_files` 仅保留已知非空 `.py`；含 `has no return`/`data entry`/`data_entry`/`incomplete generated entry` 的 issue 文件优先，其余按 issue 顺序；去重并封顶 `PROJECT_REPAIR_TARGETED_MAX_FILES=2`；未知/空文件忽略；无目标返回 `[]`。
  - 证据：`TestS2DeepRepairTargetedFallback::test_target_files_prioritize_entry_and_respect_cap`、`test_target_files_ignore_unknown_and_empty`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.2
- [x] **C-7 单文件定向 prompt 与源码接线**
  - DoR：项目级 repair 将全部文件与问题合并，无单文件 prompt。
  - DoD：`_deep_repair_targeted_prompt` 仅含 target 源码（`CodeAgent._format_files({target: ...}, keep_full={target}, budget=80000)`），明确 `SINGLE-FILE CRITICAL REPAIR`、`filename:target`、完整文件、保留声明符号、data entry 必须 `return`；deep repair `if not repaired:` 分支在 `PROJECT_REPAIR_FALLBACK_ENABLED=True` 时调用 `_deep_repair_target_files` 与 `_run_deep_repair_targeted_fallback(..., trigger_reason=project_repair_truncated|project_repair_no_valid_file)`，无 accepted 时 `break`，有 accepted 时进入既有 recompute/下一轮。
  - 证据：`TestS2DeepRepairTargetedFallback::test_targeted_prompt_is_single_file_and_states_entry_rule`、`test_deep_repair_truncated_project_uses_targeted_fallback`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.2
- [x] **C-8 完整单文件候选接受、P-384 事务预验与 trace**
  - DoR：项目级回复被 P-375 拒绝后直接 `break`，无降级调用。
  - DoD：独立单文件完整回复经 `_extract_mergeable_repair_files(..., promote_main=False)` 提取；通过 compile/契约/完整性检查后走 `snapshot_round`→`validate_stage10_candidate`→`evaluate_round`；接受时调用 `granted_write_files` 并记 `accepted=[target]`；trace 行 `phase="deep_repair_targeted"`、`attempt/max_attempts=2/reason/error_summary/rejected/model/truncated` 与平铺 `round/trigger_reason/reject_reason/target_issues/usage`。
  - 证据：`TestS2DeepRepairTargetedFallback::test_fallback_accepts_complete_single_file_and_writes`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.2/§6
- [x] **C-9 截断候选拒绝且不合并项目级截断回复**
  - DoR：P-375 对项目级截断回复整回复拒绝（既有回归）；定向路径不存在。
  - DoD：项目级截断回复不被提取/合并（降级只使用新的独立单文件请求）；单文件定向回复仍截断时 `reject_reason="truncated"`，`files` 不变、不写盘、trace `rejected=[target]`。
  - 证据：`TestS2DeepRepairTargetedFallback::test_fallback_rejects_truncated_single_file_reply`；P-375 既有用例 `tests/test_p375_truncated_repair_guard.py`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.2
- [x] **C-10 preflight 回归候选回滚不写盘**
  - DoR：定向路径无事务预验。
  - DoD：`evaluate_round` 拒绝（`preflight_regression`）时 `deep_round.restore()` 恢复 `files`，不调用 `granted_write_files`，trace `reject_reason="preflight_regression"`、`accepted=[]`、`rejected=[target]`。
  - 证据：`TestS2DeepRepairTargetedFallback::test_fallback_preflight_regression_rolls_back`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.2
- [x] **C-11 回退开关恢复原 `if not repaired: break`**
  - DoR：无回退开关。
  - DoD：`PROJECT_REPAIR_FALLBACK_ENABLED=False` 时 helper 不调用 LLM、不写 `deep_repair_targeted` trace、返回原 `files, []`；循环恢复直接 `break`，既有 `project_repair` trace 与 P-375 整回复拒绝不变。
  - 证据：`TestS2DeepRepairTargetedFallback::test_fallback_rollback_flag_disables_targeted_call`、`test_deep_repair_truncated_project_uses_targeted_fallback`；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.2
- [x] **C-12 深修循环预算/no_progress 与共享 recompute 不变**
  - DoR：项目级合并后 recompute 内联在循环中。
  - DoD：`for _round in range(1, 3)` 仍最多 2 轮；定向接受后仍喂 `_deep_no_progress.observe(issue_digest(...))`（stalled 记 `repair_stalled` 并 break）；`_deep_repair_next_issues` 复用 `deep_validate_files`/`check_entry_completeness`/`_deep_repair_counts`/`_critical_deep`/`check_symbol_contract`/`import_resolution_issues`/`_data_entry_return_issues`，项目级与定向路径共用；不新增总轮数或输出预算。
  - 证据：源码接线断言与 P-375/P-384 回归；[IMPLEMENTATION.md](./IMPLEMENTATION.md) §4.2
- [x] **C-13 红线与既有语义回归**
  - DoR：既有 P-262/P-375/P-384/P-386/P-387/P-388/P-391/P-393 语义需保持。
  - DoD：定向回归 126 passed；全量 pytest 既有 6 项环境性失败基线不增；零新增依赖、不改 `exit_codes.py`/`RETRYABLE_EXIT_CLASSES`/`gate_registry`/pre-commit/CI；未触碰既有 dirty/untracked 文件。
  - 证据：[IMPLEMENTATION.md](./IMPLEMENTATION.md) §8-§9、§5 测试读数

## 2. 偏差登记

| 编号 | 偏差 / 实施选择 | 影响与对账 |
|---|---|---|
| D-1 | `_extract_mergeable_repair_files` 新增可选 `promote_main=True` 并透传 `_extract_valid_repair_files`；S-2 fallback 传 `promote_main=False` | 防止单文件 `data.py` 被误 promote 成 `main.py` 后被入口契约拒绝；符合 P-267，既有调用默认不变 |
| D-2 | S-1 使用 `_chat`（非 `_chat_with_ladder`）并按设计在 `budget < 32768` 时升 32768 重呼一次；新增 `ladder_history` 行与 `attempt_ledger` 记录 | 与 DESIGN §3.1 预算策略一致；不改变 `_chat_with_ladder` 全局策略；关闭开关时零额外记录 |
| D-3 | S-1 修复 prompt 使用泛化 data entry 提示（`such as get_dataset`）并逐行附 P-262 issue 原文 | 适配任意 data entry 文件名/函数名；P-262 判据与终局文案不变 |
| D-4 | S-2 对每个 target 均复验 `check_entry_completeness`（非入口文件天然为空），并抽取共享 `_deep_repair_next_issues` | 略严但无误拒；项目级与降级路径等价，无 P-262/ P-384 语义变化 |
| D-5 | S-2 主循环接线使用源码断言 + helper 端到端测试，未构造完整 `_execute_code_generation_impl` 重型夹具 | 沿用 P-393 测试策略；helper/事务/接线均有直接断言，现场复验待后续批次 |

## 3. 红线检查

- [x] 零新增第三方依赖（仅 stdlib 与仓内既有模块）。
- [x] 不改 `exit_codes.py` / `RETRYABLE_EXIT_CLASSES` / `gate_registry` / pre-commit / CI。
- [x] 不改 P-262 `check_entry_completeness` 判据/文案/`entry_contract` 终局门。
- [x] 不改 P-375 整回复拒绝、P-384 事务与 no_progress 判据、P-386/P-387 语法恢复、P-388 截断阶梯/smoke、P-389/P-391/P-393 语义。
- [x] 未触碰 `researchclaw/pipeline/patch_edit.py`、`spec/arc-eval-scenario-guardrails/RESEARCH.md`、`tests/test_p377_repair_surface_guards.py` 及 `arc-p*.tgz`、历史日志。
- [x] 未 commit / push（等待用户明确指令）。

## 4. 约束对账

| 约束 | 对账 |
|---|---|
| P-262 | 判据/终局门不变；S-1 仅提前复用，失败保留原文件由终局门裁决 |
| P-375 | 整回复拒绝不变；S-1/S-2 候选均拒绝截断；不抢救项目级截断回复部分文件 |
| P-384 | 每候选沿用 `snapshot_round`/`validate_stage10_candidate`/`evaluate_round`/`granted_write_files`/`_deep_no_progress`，不新增判据 |
| P-386/P-387/P-388 | 语法恢复与截断阶梯/smoke 不变；S-1 位于 syntax 块后、smoke 前 |
| P-393 | 三回退常量与分段蓝图/数据入口/probe 修复语义不变；本批新增两个独立开关 |
| 零新增依赖/零门禁退出码 | 见 §3 红线检查 |

## 5. 测试读数

| 测试 | 读数 |
|---|---|
| `python -m pytest tests/test_p395_entry_completion_repair.py -q` | **13 passed**（S-1 5 例 + S-2 8 例） |
| `python -m pytest tests/test_p395_entry_completion_repair.py tests/test_entry_completeness.py tests/test_p375_truncated_repair_guard.py tests/test_p384_repair_probe_transaction.py tests/test_p386_syntax_recovery.py tests/test_p387_syntax_recovery_retry_diag.py tests/test_p388_generation_resume_gates.py tests/test_p391_monitor_contract.py tests/test_p393_contract_guards.py -q` | **126 passed** |
| `python -m pytest -q --disable-warnings --maxfail=20` | **5512 passed, 6 failed, 111 skipped, 97 warnings in 274.91s** |
| 6 failed 归因 | 与基线一致的既有环境性失败：`test_hitl_advanced.py::TestHookRegistry::test_shell_hooks`（WinError 193）；`test_memory_system.py::TestEmbeddings::{test_tfidf_fallback,test_tfidf_normalized,test_embed_batch,test_backend_detection}`（Keras 3/tf-keras）；`test_rc_sentinel.py::TestSentinelScript::test_sentinel_script_is_valid_bash`（bash 路径） |

## 6. 门禁读数（P-395）

- `python scripts/spec/dc_validator.py --check-frontmatter --check-links`（contract-guards 4 + entry-completion-repair 4）：**8 文件，0 违规**
- `python tools/spec_runner/spec_runner.py step-gate --session specwf-p395-entry-completion-repair --expect research design implement verify finalize`：**pass（5/5）**
- `python tools/spec_runner/spec_runner.py step-gate --session specwf-p394-entry-completion-repair --expect research design implement verify finalize`：**pass（5/5；末次 finalize 重绑 8 文档 digest）**
- `verify-anchor --session specwf-p394-entry-completion-repair` / `specwf-p395-entry-completion-repair`：**全部锚点真实，0 硬性 / 0 软性 → pass**
- `step_enforce`（本地 / `--base main`）：**pass**（P-394/P-395 末次 finalize 与 contract-guards 4 + entry-completion-repair 4 共 8 文档 digest 一致）
- `console_gen --check` / `repo_stats --check`：**一致**
- `grandfather_gate` / `ci_coverage_check` / `private_config_check` / `rework_graph_check` / `blackbox_check` / `code_agent_wiring_check` / `roadmap_coverage_check`：**通过**

## 7. 最终结论

**Step 10 结论**：C-1..C-13 全部通过。S-1 生成期入口完整性早检 + 单文件定向修复、S-2 deep repair 项目级回复截断后定向单文件降级均已落盘并带独立回退常量；定向回归 126 passed，全量 5512 passed / 6 failed（既有环境性失败不增）/ 111 skipped；零新依赖、不改退出码/门禁/CI 与既有语义。C 站现场复验见 §8（C-18：S-2 生效、S-1 未触发，新失败链移交 P-396）。

## 8. C-18 现场复验记录（2026-12-19）

> 现场 `<C-STATION-HOST>`，部署树 `~/arc-p395-src`（`origin/main` commit `acf9000`，含 P-395），run `~/arc-runs/p395-onsite-stage10`，日志 `p395-stage10.log`；只读检查，未修改原 run 目录。

| 项 | 读数 | 判定 |
|---|---|---|
| Run 读数 | 2026-12-19 14:33:15–16:40:52 CST，耗时 `7657.4 s`，tokens `51,859,701`，`exit_class=probe_contract` | Stage 10 失败（新失败链，非 P-395 回归） |
| 最终失败 | `data_entry: get_dataset: AttributeError: '_ProbeConfig' object has no attribute 'seed'`；`probe_report.json`/`gate_report.json`/`stage_verdict.json` 均记录 probe `data_entry` 失败 | 探针配置发现缺口，移交 P-396 |
| S-1 入口完整性早检 | 生成 `data.py` 有 `return`；`codegen_diag.json` 无 `entry_completeness` 条目 | 未触发（不在 S-1 判据范围，非失效） |
| S-2 深修截断定向降级 | 项目级 `project_repair` 被 P-375 判截断（`response_chars=61159, truncated=true, finish_reason=length`）；随后 `repair_trace.jsonl` 记 `phase="deep_repair_targeted"`, `round=1`, `max_attempts=2`, `reason="project_repair_truncated"`, `accepted=["models.py"]`；日志 `Stage 10 deep repair: targeted single-file repair accepted models.py` / `project reply unusable; targeted fallback accepted 1 file(s): models.py` | **现场生效**，`models.py` 单文件定向修复接受 |
| 新失败链 | Review 第 1 轮接受 `data.py` 改写（`agent_runs/attempt_001` 7089B 兼容版 → `attempt_002` 起 4985B 错误版，引入 `config.n_points`/`config.cal_fraction`/`config.changepoint_tolerance`，`ExperimentConfig` 未定义）；revalidation sandbox 报 `AttributeError: 'ExperimentConfig' object has no attribute 'n_points'`，exec-fix 候选连续语法/符号回退耗尽后 `score=1.00`；探针 `_find_config` 只识别 `Config` 找不到 `ExperimentConfig` → `_ProbeConfig(None)` 仅含 `REDUCED` 属性缺 `seed`；probe repair 仅替换 `get_dataset` 候选被预验 `dataset_shape`（`AssertionError: X must be 2-D, got shape ()`）以 `no_progress` 拒绝并回滚；16:40:52 终局 `probe_contract` | 三个机制缺口叠加：Review 静态守卫盲区 + exec-fix 失败未回滚/score 误报 + probe 配置发现/假配置缺口；根因分析与立项见 P-396 |
| 关键产物 | `stage-10/stage_verdict.json`、`integration_probe.json`、`probe_report.json`、`repair_trace.jsonl`、`late_write_guard.json`、`late_rewrite_guard.json`、`agent_runs/attempt_001..004`、`architecture_spec.yaml` | E1 证据闭合，供 P-396 RESEARCH 引用 |
