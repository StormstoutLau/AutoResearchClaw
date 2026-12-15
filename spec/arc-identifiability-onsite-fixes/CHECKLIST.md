---
id: arc-identifiability-onsite-fixes-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-16
depends: [arc-identifiability-onsite-fixes-IMPLEMENTATION]
upstream: arc-identifiability-onsite-fixes-IMPLEMENTATION
---

# 验收清单：现场核验后的两处修复

> **Spec 步骤**：T1。逐项绑定 E1 证据。

## 1. 功能验收

| # | 验收项 | 证据 | 结论 |
|---|---|---|---|
| C-1 | 真值写在 `datasets[].ground_truth` 时不再判缺失 | `test_nested_ground_truth_counts_as_declared`、`test_field_plan_only_misses_controls` | ✅ |
| C-2 | 顶层与嵌套都没有真值 → 仍不可补救 | `test_ground_truth_absent_everywhere_is_still_unrecoverable`（4 参数化：空列表 / 无该键 / 空块 / 非列表） | ✅ |
| C-3 | 顶层 `definition` 仍满足判据（不放宽到底） | `test_top_level_definition_still_satisfies_the_gate` | ✅ |
| C-4 | `ambiguity_rule` 降为可补救，`definition` 仍不可补救 | `test_missing_ambiguity_rule_is_recoverable_only`、`test_missing_ground_truth_definition_is_unrecoverable` | ✅ |
| C-5 | B 档返回 `PAUSED` + `decision=unidentifiable_design` + `plan_meta.json`（含 `next_action`），不再设 `exit_class` | `test_missing_controls_pauses_for_identifiability` | ✅ |
| C-6 | 嵌套真值 + controls 的计划不被 Stage 09 拦下 | `test_nested_truth_plan_is_not_paused_by_stage9` | ✅ |
| C-7 | BUG-12 兜底 plan 只留痕（`outcome=identifiability_not_gated`），不判档 | `test_fallback_plan_is_recorded_not_gated` | ✅ |
| C-8 | `n_pred` 可从 `structured_results` 读出，支持 `n_predictions` 别名与 `seeds` 列表形态 | `test_n_pred_is_read_from_structured_results`、`test_n_predictions_alias_is_accepted_in_records`、`test_structured_results_accepts_seed_list_and_singular_key` | ✅ |
| C-9 | 真实形态无读数时仍返回 `None`（不用 0 冒充） | `test_real_shape_without_any_n_pred_still_returns_none` | ✅ |
| C-10 | 草稿携带新读数与来源字符串 | `test_draft_carries_the_structured_reading` | ✅ |

## 2. 测试与回归

| 项 | 读数 |
|---|---|
| 定向 `test_p372 + test_p363` | **30 passed**（1.12 s） |
| `test_p368 + test_p367 + test_p348 + test_stage_claim_hooks` | **119 passed**（2.63 s） |
| `test_rc_executor + test_research_plan` | **233 passed**（50.48 s） |
| 依赖 | 零新增第三方依赖 |

## 3. 与 DESIGN 的偏差（已回写）

| # | 偏差 | 处置 |
|---|---|---|
| E-1 | O-10 的修法比预案多一项「兜底 plan 不判档」 | 写入 DESIGN §D-3；预案只写「兜底补两栏」，实现时判定「伪造 controls 比缺失更危险」，改为留痕 |
| E-2 | 预案未含 B 档状态变更，实际按用户裁决改为 PAUSED | DESIGN §D-2 记录；现场 2/2 失败是裁决依据 |

## 4. 未覆盖与风险

| # | 事项 | 处置 |
|---|---|---|
| O-1 | 新 prompt 下模型是否稳定产出 `controls` 仍未测 | 下一次现场 run 读 `plan_meta.json` 是否仍出现 `unidentifiable_design`；若仍高频，考虑加 few-shot |
| O-2 | `code_ref` 的 `file:line` 仍未解析（O-6） | 后续批：解析行号并校验 `1 <= line <= 行数` |
| O-3 | 2 个现场样本都早于 P-363 prompt 改动 | 结论对「旧 run 可恢复」成立；对「新 run 产出率」不作断言 |

## 5. 回退确认

删除 `_ground_truth_blocks` / `_ground_truth_defined`、把 B 档状态改回 `FAILED` 并补
`exit_class`、删 `_plan_source` 与兜底分支、删 `_n_pred_from_structured` 即完全回退；
无落盘格式变更、无数据迁移。
