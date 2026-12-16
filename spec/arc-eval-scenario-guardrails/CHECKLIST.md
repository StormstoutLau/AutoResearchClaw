---
id: arc-eval-scenario-guardrails-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-16
depends: [arc-eval-scenario-guardrails-IMPLEMENTATION, arc-eval-scenario-guardrails-DESIGN]
upstream: arc-eval-scenario-guardrails-IMPLEMENTATION
---

# 验收清单：E-1 场景声明契约 / E-3 标定不变量（P-380）

> **Feature**: arc-eval-scenario-guardrails（P-380 T1 实施批）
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
| O-1 | E-2 按族模板（阈值推导/事件提取/margin 匹配）未实施 | 后续 T1 批（P-B）；本批只落声明与不变量 |
| O-2 | E-4 退化报告/诊断码未实施；E-5 生成提示与 Stage 10 数据层接线未实施 | 后续 P-B/P-C；当前 U-3 尚未传 `changepoints`/`evaluation_range`，含变点判据待数据层传入生效 |
| O-3 | 现场 run 未验证新声明是否由生成侧产出（现场 `identifiability` 块仍 `undeclared`） | P-B/E-5 排查 prompt→架构规范落盘链路（D-1 观察期） |

## 5. 回退确认

回退 IMPLEMENTATION §2 的 2 个文件改动即完全回退（无配置/schema/门禁变化）。
