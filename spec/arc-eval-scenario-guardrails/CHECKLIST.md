---
id: arc-eval-scenario-guardrails-CHECKLIST
type: design
version: 1.3
status: accepted
date: 2026-12-16
depends: [arc-eval-scenario-guardrails-IMPLEMENTATION, arc-eval-scenario-guardrails-DESIGN]
upstream: arc-eval-scenario-guardrails-IMPLEMENTATION
---

# 验收清单：E-1/E-3（P-380）+ E-2/E-5（P-381）+ E-4（P-382）+ R-1 微批（P-383）

> **Feature**: arc-eval-scenario-guardrails（P-380 T1 实施批；P-381 T1 增补见 §6；P-382 T1 增补见 §8；P-383 微批见 §10）
> **Spec 步骤**: Step 7-8, Step 10。逐项绑定 E1 证据。

## 1. 功能验收

| # | 验收项 | 证据（测试） | 结论 |
|---|---|---|---|
| C-1 | E-1 7 码集合正确且与 B-42 十码 `CODES` 分离 | `test_evaluation_codes_are_separate_from_b42_codes` | ✅ |
| C-2 | 缺失 `evaluation_scenario` ⇒ `parse` 返回 None 且 `evaluate_evaluation_scenario` 判 `undeclared` + warning code | `test_parse_missing_scenario_returns_none_and_warns` | ✅ |
| C-3 | 解析带出 family/condition/split/detection_target | `test_parse_scenario_carries_declared_fields_and_metric_target` | ✅ |
| C-4 | 现场形态 `cal=[0..152]` 含 cp128 ⇒ `contains_declared_changepoint=True`，`disjoint=True`（eval 153..511） | `test_purity_onsite_contaminated_cal_mask_is_flagged` | ✅ |
| C-5 | 纯净负例 `cal=[0..127]`/eval `[128..511]`/cp128 ⇒ `contains=False` | `test_purity_clean_split_excludes_first_changepoint` | ✅ |
| C-6 | 闭区间共享端点 `cal=[0..128]`/eval `[128..511]` ⇒ `contains=True` 且 `disjoint=False` | `test_purity_shared_endpoint_counts_as_overlap_and_changepoint` | ✅ |
| C-7 | 无变点/无 evaluation_range ⇒ `first_cp=None`、`disjoint=None`（不冒充 True） | `test_purity_without_truth_or_eval_range_is_unknown_not_false_pass` | ✅ |
| C-8 | 合法 A 族声明零 issue | `test_clean_a_scenario_has_no_issue` | ✅ |
| C-9 | A 族污染校准 ⇒ `evaluation_calibration_contains_changepoint` | `test_a_family_with_contaminated_calibration_is_flagged` | ✅ |
| C-10 | B 族 `contaminated` 诚实出口允许污染校准（不报错） | `test_b_family_contaminated_calibration_is_allowed_honest_exit` | ✅ |
| C-11 | 洁净端点边界 `[0,127]`/`[128,511]` 通过 | `test_clean_calibration_endpoint_boundary_passes` | ✅ |
| C-12 | 端点共享 / `disjoint: false` ⇒ `evaluation_split_overlap` | `test_split_overlap_code_for_shared_endpoint_or_disjoint_false` | ✅ |
| C-13 | 未知 family、family/condition 矛盾、family/method 矛盾 ⇒ `evaluation_scenario_family_invalid` | `test_family_invalid_for_unknown_family_and_contradictions` | ✅ |
| C-14 | 非法 calibration_source / `constant_justified` 缺 `justification_ref` / 缺 policy ⇒ `evaluation_threshold_source_missing` | `test_threshold_source_missing_for_bad_source_or_constant_without_ref` | ✅ |
| C-15 | 累计/单调 + peak_prominence、未知 mode、onset + peak_prominence ⇒ `evaluation_event_extraction_mismatch` | `test_event_extraction_mismatch_for_cumulative_peak_and_unknown_mode` | ✅ |
| C-16 | E 族配 event extraction 等 alarm 机制 ⇒ `evaluation_aggregate_has_alarm`；`mode=none`+`statistical_test` 干净 | `test_aggregate_family_with_alarm_mechanism_is_flagged` | ✅ |
| C-17 | `evaluation_scenario_issues(None)` 返回空（缺声明由上层 warn） | `test_missing_scenario_returns_empty_issues` | ✅ |
| C-18 | 声明合法通过 `evaluate_blueprint` 无 warning | `test_declared_clean_scenario_passes_without_warning` | ✅ |
| C-19 | 旧 identifiability 块缺 scenario ⇒ status 仍 pass/codes 空，仅 warnings 记 `evaluation_scenario_undeclared` | `test_old_identifiability_block_without_scenario_warns_not_fails` | ✅ |
| C-20 | 声明存在且违反 ⇒ `evaluate_blueprint` status=fail、report 落相同 code | `test_declared_but_violated_scenario_fails` | ✅ |
| C-21 | warnings 非空时 report 追加 `warning_codes`；旧缺块路径保持 7 键无 warning 键 | `test_report_records_scenario_warning_without_breaking_old_schema` | ✅ |

## 2. 测试与回归

| 项 | 读数 |
|---|---|
| 新文件 `test_p380_eval_scenario_contract.py` | **21 passed**（0.71 s）；红→绿记录 `20 failed, 1 passed` → `21 passed`（见 IMPLEMENTATION §4） |
| 相关回归 7 文件（p360/p363/p366/p367/p368/p372/p373） | **121 passed**（13.77 s） |
| 语料自检 `scripts/identifiability_corpus_check.py` | `cases=20 positive=15 negative=5 families=10 codes=10/10 violations=0` |
| 依赖 | 零新增第三方依赖 |

## 3. 与 DESIGN 的偏差（已回写 §9.2）

| # | 偏差 | 处置 |
|---|---|---|
| V-1 | E-1 码族独立 `EVALUATION_SCENARIO_CODES`，不并入既有 `CODES` | DESIGN §9.2 记录；保持 B-42 十码/20 例语料对账不变 |
| V-2 | `derive_calibration_purity` 增可选 `evaluation_range`；缺省 `disjoint=None` | §4 接口签名同步；缺参不冒充布尔结论 |
| V-3 | `evaluate_blueprint` 增 `warnings`；report 仅在 warnings 非空时追加键 | 旧 7 键报告契约与测试保持通过 |
| V-4 | family/method/condition 仅做明确矛盾最小矩阵；E/B 阈值来源可缺省 | DESIGN §9.2 记录；避免对 B/E 诚实出口误伤 |

## 4. 未覆盖与风险

| # | 事项 | 处置 |
|---|---|---|
| O-1 | E-2 按族模板（阈值推导/事件提取/margin 匹配）未实施 | 已在 P-381 实施（见 §6 C-22..C-29） |
| O-2 | E-4 退化报告/诊断码未实施；E-5 生成提示与 Stage 10 数据层接线未实施 | E-5 已在 P-381 实施（§6 C-31..C-36）；E-4 已在 P-382 实施（§8 C-36..C-46） |
| O-3 | 现场 run 未验证新声明是否由生成侧产出（现场 `identifiability` 块仍 `undeclared`） | P-381 已补生成提示与数据层传参、P-382 提供 `evaluation_report.json` 读数入口；C 站部署后观察（D-1 观察期） |
| O-4 | P-382 后 C 站现场 run 尚未执行（`evaluation_report.json` 真实读数 / fail 线未定） | 部署 P-381/P-382 后按 D-2 观察期取读数，再决定 fail 线 |

## 5. 回退确认

回退 IMPLEMENTATION §2 的 2 个文件改动即完全回退（无配置/schema/门禁变化）。

## 6. P-381 增补验收（E-2 + E-5）

| # | 验收项 | 证据（测试） | 结论 |
|---|---|---|---|
| C-22 | A 族 `derive_threshold`：校准分位（alpha=0.1 ⇒ 18.1）/ max+margin（25.0）/ `policy.value` 锁定值优先 | `test_derive_threshold_a_calibration_quantile_and_max_margin` | ✅ |
| C-23 | A 族空校准分数 ⇒ ValueError | `test_derive_threshold_a_requires_calibration_scores` | ✅ |
| C-24 | C 族 EWMA 渐近限 `L·σ·sqrt(λ/(2-λ))`（λ=0.10→L=2.70；λ=0.20→L=2.86）；CUSUM `h·σ` 与 ARL0=370⇒h=4.77 | `test_derive_threshold_c_ewma_control_limit`、`test_derive_threshold_c_cusum_from_h_or_arl0` | ✅ |
| C-25 | D 族验证集 `1-target_fpr` 分位 / 锁定值；F 族必须数值 value+`justification_ref` | `test_derive_threshold_d_validation_target_fpr`、`test_derive_threshold_f_literature_requires_value_and_ref` | ✅ |
| C-26 | E 族无告警阈值抛 ValueError；B 族无校准策略抛 ValueError、有滚动基线分数可用 | `test_derive_threshold_e_aggregate_has_no_alarm`、`test_derive_threshold_b_honest_exit_vs_rolling_baseline` | ✅ |
| C-27 | `peak_prominence` 等值平台折叠到首点；`min_separation` 按高分 NMS；`merge_gap` 合并取高分 | `test_extract_events_peak_prominence_plateau_single_event`、`test_extract_events_peak_nms_keeps_higher_and_merge_gap` | ✅ |
| C-28 | `first_crossing`（含 warmup）/ `alarm_reset`（每次越限段段首）/ `window_boundary`（涂抹平台尾边界）/ `none` / 未知 mode 抛 ValueError | `test_extract_events_first_crossing_and_warmup`、`test_extract_events_alarm_reset_emits_each_excursion_start`、`test_extract_events_window_boundary_collapses_plateau_to_trailing_edge`、`test_extract_events_none_empty_and_unknown_mode` | ✅ |
| C-29 | `match_events`：无预测时 counts 正确（precision=None/recall=f1=0.0）；margin 一对一与有符号 delays；容差边界含等号；模板管线从纯校准找回 3 个植入峰（tp=3,fp=0,fn=0） | `test_match_events_onsite_no_predictions_reports_counts`、`test_match_events_margin_matching_and_delays`、`test_match_events_one_to_one_and_tolerance_boundary`、`test_template_pipeline_recovers_planted_peaks_from_pure_calibration` | ✅ |
| C-30 | 审查 R-1：畸形 `calibration_split`（非数值/反向/单元素）⇒ `evaluation_split_malformed`；合法 split 不误报 | `test_malformed_calibration_split_is_flagged_not_silently_skipped` | ✅ |
| C-31 | E-5 提示：`architecture_planning` 含 `evaluation_scenario`/`calibration_split`/`calibration_quantile`；`generate_single_file` 含按族模板/禁 `median`/`evaluation_report.json`/`build_monitor_inputs` | `test_prompts_request_evaluation_scenario_and_family_templates` | ✅ |
| C-32 | `dataset_truth(result)` 读取 probe `dataset_shape` 步骤 `truth`；缺失返回 `{}` | `test_dataset_truth_reads_probe_step_summary` | ✅ |
| C-33 | 真实 probe 记录 `changepoints` 与 `test_mask` 闭区间 | `test_probe_records_dataset_truth_for_stage10` | ✅ |
| C-34 | Stage 10 端到端：probe 真值传入 `evaluate_blueprint` 后，声明校准 `[0,110]` 与真值 cp=100/`test_mask=[64,127]` ⇒ `evaluation_calibration_contains_changepoint` 判 fail（`exit_class=unidentifiable`） | `test_stage10_passes_probe_truth_to_evaluation_scenario_check` | ✅ |
| C-35 | 测试读数：`test_p381` **23 passed**（4.62 s）；回归 A 142 / B 66 / C 92 / D 76 全通过；语料 10/10 | IMPLEMENTATION §7.3 | ✅ |

## 7. P-381 偏差与回退

| # | 偏差 | 处置 |
|---|---|---|
| V-5 | E-1 码族 7→8（新增 `evaluation_split_malformed`），仍独立于 B-42 十码 | `test_p380` 码集合断言更新；DESIGN §10.2 记录 |
| V-6 | `derive_threshold` 的 `cal_scores` 可选；D 族复用传验证集分数；E/B 无策略抛 ValueError（诚实出口） | DESIGN §10.2 记录 |
| V-7 | `window_boundary` = 越限段尾边界；`peak_prominence` 平台折叠到首点 | 同上 |
| V-8 | `match_events` 增返 `precision/recall/f1`（与计数同现）；`tolerance` 含等号 | 同上 |
| V-9 | probe `truth` 仅挂既有 `dataset_shape` 步骤；`evaluation_range` 取 `test_mask` 闭区间 | 同上 |
| V-10 | ARL 表只内联已核验锚点（Lucas & Saccucci / NIST / Hawkins & Olwell）；其他目标需显式 `L`/`h` | 同上 |

- **回退**：见 IMPLEMENTATION §7.5；无配置/schema/门禁变化。

## 8. P-382 增补验收（E-4 + D-1..D-4 裁决）

| # | 验收项 | 证据（测试） | 结论 |
|---|---|---|---|
| C-36 | 现场形态 8 条件×3 seeds 报告触发 `evaluation_calibration_contains_changepoint` / `evaluation_no_predictions` / `evaluation_degenerate_scores`（frechet unique=16，tau 39/hier 42 不触发）/ `evaluation_threshold_unused`（列出 tau_kl_threshold 等）/ `evaluation_all_conditions_identical` / `evaluation_fallback_delay` / `evaluation_duplicate_helper`（build_monitor_inputs 漂移），不含 overlap 与 zero_true | `test_onsite_shape_report_flags_all_degradation_codes` | ✅ |
| C-37 | 报告字段：`status=warn`、`scenario.declared/family/threshold_method`、`split.contains_declared_changepoint/disjoint/truth_available`、8 条件计数（tau n_pred=0/n_true=2）、`diagnostic_codes` 与 diagnostics 文案 | 同上 | ✅ |
| C-38 | 干净 A 族（分位阈值、阈值键被代码引用、无重复 helper、分数分布健康、split 纯净）⇒ `diagnostics=[]`、`status=pass`、`diagnostic_codes=[]` | `test_clean_a_scenario_report_has_no_diagnostics` | ✅ |
| C-39 | results 缺失仍产出报告：`results_available=false`、`evaluation_results_unavailable`、`truth_available=false`、`contains_declared_changepoint=false`（不冒充） | `test_results_unavailable_still_reports` | ✅ |
| C-40 | 场景未声明 ⇒ `evaluation_scenario_undeclared`；缺 negative 控 ⇒ `evaluation_no_negative_control`（positive 不误报）；B 族/contaminated ⇒ `evaluation_not_identifiable`；E 族带 alarm 计数 ⇒ `evaluation_alarm_on_aggregate` | `test_scenario_and_control_diagnostics` | ✅ |
| C-41 | 零真值 ⇒ `evaluation_zero_true_events`；split 相交 ⇒ `evaluation_calibration_overlap`；`score_min==score_max` ⇒ `evaluation_degenerate_scores`（ptp==0） | `test_zero_true_overlap_and_degenerate_ptp` | ✅ |
| C-42 | Stage 10 端到端：生成 main.py 写出 results.json（n_pred=0）后，`stage-10/evaluation_report.json` 落盘、`report.results_available=true`、含 `evaluation_no_predictions`、`status=warn`、`evaluation_report.json` 在 `StageResult.artifacts` 且阶段状态仍 DONE（不阻断、不新增门禁序号） | `test_stage10_writes_evaluation_report_artifact` | ✅ |
| C-43 | 全部诊断码初始 warn 级（15 码常量集合 `DIAGNOSTIC_CODES`），无 fail 升级 | `eval_quality.py` `DIAGNOSTIC_CODES` + 报告 `diagnostics[*].severity` | ✅ |
| C-44 | D-1..D-4 裁决记录写入 DESIGN §11.3（维持 fail-closed 边界 / 观察期 warn / 六族模板与零依赖 / D 级 split 派生） | DESIGN §11.3 | ✅ |
| C-45 | 测试读数：`test_p382` **6 passed**（3.79 s）；回归 A 171 passed（20.10 s）/ B 82 passed（2.15 s） | IMPLEMENTATION §8.3 | ✅ |

## 9. P-382 偏差与回退

| # | 偏差 | 处置 |
|---|---|---|
| V-11 | 不新增 gate id/门禁序号；诊断走 `evaluation_report.json` 的 `status`/`diagnostic_codes` 字段 + `logger.warning`（§3.5 report 字段分支） | DESIGN §11.2 记录 |
| V-12 | `evaluation_degenerate_scores` 初值：唯一值 <5 或 ptp==0；给 `n_timesteps` 时唯一值 ≤5% 也计入 | 同上 |
| V-13 | `experiment/results.json` 优先、`stage-10/results.json` 回退；皆缺仍产出报告并记 `evaluation_results_unavailable` | 同上 |
| V-14 | 新增 `evaluation_results_unavailable` 码（原 §3.4 表未列） | 同上 |
| V-15 | `evaluation_threshold_unused` 只扫名称含 threshold 的配置数值键 | 同上 |

- **回退**：见 IMPLEMENTATION §8.5；无配置/schema/门禁变化。

## 10. P-383 微批验收（复核 R-1）

| # | 验收项 | 证据（测试） | 结论 |
|---|---|---|---|
| C-46 | E+none（E-1 合法）不再触发 `evaluation_not_identifiable`（仍可报 `evaluation_alarm_on_aggregate`） | `test_e_family_none_is_not_flagged_not_identifiable` | ✅ |
| C-47 | C+none（E-1 合法）不再触发 `evaluation_not_identifiable` | `test_c_family_none_is_not_flagged_not_identifiable` | ✅ |
| C-48 | B+contaminated / B+none 仍触发 `evaluation_not_identifiable`（B 族诚实出口） | `test_b_family_contaminated_and_none_are_flagged_honest_exit` | ✅ |
| C-49 | A+pure_prechange 干净场景不出 `evaluation_not_identifiable` | `test_a_family_pure_prechange_remains_clean` | ✅ |
| C-50 | 读数：`test_p383` 4 passed（1.05 s，TDD 红 2 failed/2 passed 0.97 s）；回归 A 11 文件 175 passed（23.55 s）/ B 8 文件 82 passed（2.47 s）；语料 10/10 | IMPLEMENTATION §9.3 | ✅ |

## 11. P-383 偏差与回退

| # | 偏差 | 处置 |
|---|---|---|
| V-16 | `evaluation_not_identifiable` 仅 `family == "B"` 触发，不再由 `condition in {"contaminated","none"}` 单独触发 | DESIGN §11.4 记录；与 §3.4「B 族诚实出口」一致 |

- **回退**：见 IMPLEMENTATION §9.5；无配置/schema/门禁变化。
