---
id: arc-eval-scenario-guardrails-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-eval-scenario-guardrails-DESIGN, arc-eval-scenario-guardrails-RESEARCH]
upstream: arc-eval-scenario-guardrails-DESIGN
---

# 实施：E-1 场景声明契约 + E-3 标定区间不变量（P-380）

> **Feature**: arc-eval-scenario-guardrails（P-380 T1 实施批）
> **创建日期**: 2026-12-16
> **状态**: verified（E-1/E-3 已实施；E-2/E-4/E-5 未实施）
> **Spec 步骤**: Step 5-6 / Step 9
> **基于设计**: [DESIGN.md](./DESIGN.md) §3.1、§3.3、§4、§9
> **基于调研**: [RESEARCH.md](./RESEARCH.md) §3.1.2-§3.1.3、§3.2.3

---

## 1. 实施概述

P-380（T1）只实施 P-378 设计草案中的 **E-1 场景声明契约** 与 **E-3 标定区间不变量/防泄漏**：在既有 B-42 U-3 校验模块 [identifiability.py](../../researchclaw/pipeline/identifiability.py) 中新增 `evaluation_scenario` 解析、7 条 E-1 码族、闭区间标定纯度计算，并把声明校验接入 `identifiability_issues` / `evaluate_blueprint`。零新增第三方依赖；不改 U-1..U-5 十码、不改既有 `identifiability_undeclared` warn 边界、不改门禁顺序/退出类；E-2 模板、E-4 退化报告、E-5 生成提示/完整 Stage 10 数据接线留后续批。

## 2. 改动清单

| # | 文件 | 改动 |
|---|---|---|
| 1 | [identifiability.py](../../researchclaw/pipeline/identifiability.py) | 新增 E-1 码常量与 `EVALUATION_SCENARIO_CODES`（7 码独立于既有 `CODES`）；新增 `EvaluationScenario` / `EvaluationIssue` 别名、`parse_evaluation_scenario`、`evaluation_scenario_warning`、`evaluate_evaluation_scenario`、`evaluation_scenario_issues`、`derive_calibration_purity`；`identifiability_issues` 增可选 `changepoints`/`evaluation_range` 并在声明存在时纳入 E-1 判据；`evaluate_blueprint` 增可选同参数与 `warnings`（缺失声明只 warn 不改 pass/fail）；`write_identifiability_report` 仅在 warnings 非空时追加 `warnings`/`warning_codes` |
| 2 | [test_p380_eval_scenario_contract.py](../../tests/test_p380_eval_scenario_contract.py) | 新增 **21 例**：码族分离、解析/缺声明 warn、闭区间纯度（现场 `cal=[0..152]`/cp128 正例、纯净负例、端点共享、无真值/无 eval 不可判）、7 码逐项正反例、`evaluate_blueprint`/report 集成与旧 7 键契约 |

### 2.1 E-1 码与判据（落地对齐 DESIGN §3.1）

| 码 | 判据（实现） |
|---|---|
| `evaluation_scenario_undeclared` | `identifiability.evaluation_scenario` 缺失 ⇒ `warnings`（不 fail）；`evaluate_blueprint` 旧块路径 `status` 保持 pass/旧失败逻辑不变 |
| `evaluation_scenario_family_invalid` | family 不在 A–F；`calibration_condition` 非法或与 A/B/D/F 组合矛盾（A→pure_prechange、B→contaminated/none、D→validation_labeled、F→literature_constant）；`threshold_policy.method/scope` 未知或与 family 矛盾（A→calibration_quantile/calibration_max_margin、B→两者或 statistical_test、C→arl、D→validation_target_fpr、E→statistical_test/literature、F→literature） |
| `evaluation_threshold_source_missing` | 需阈值的族（A/C/D/F，或 B 有 policy 时）缺/非法 `calibration_source`；`literature`/`constant_justified` 缺 `justification_ref`；E 仅当 method=literature 或显式给 source 时校验 |
| `evaluation_calibration_contains_changepoint` | A 族或 `pure_prechange`：闭区间 cal 上界 `>=` 最小已声明变点（含变点自身及其后数据）；无真值跳过 |
| `evaluation_split_overlap` | 闭区间 cal 与 declared/effective eval 相交（`_ranges_overlap`），或声明 `disjoint: false` |
| `evaluation_event_extraction_mismatch` | 未知 mode；`cumulative`/`monotone` 分数配 `peak_prominence`；`detection_target=onset` 配 `peak_prominence` |
| `evaluation_aggregate_has_alarm` | E 族出现非 `none` 的 event mode、alarm 类 threshold method（calibration_quantile/max_margin/arl/validation_target_fpr）或 event/window score kind |

## 3. 接口与回退点

| 接口 / 行为 | 实现要点 | 回退点 |
|---|---|---|
| `parse_evaluation_scenario(design) -> EvaluationScenario \| None` | 读取 `identifiability.evaluation_scenario`（也容忍顶层蓝图包装）；缺失/非映射返回 None；带出 `metric_definition.detection_target` | 删除函数与调用 |
| `derive_calibration_purity(cal_range, changepoints, evaluation_range=None)` | 闭区间语义：`cal[1] >= first_cp` 判含变点；`cal`/`eval` 交叠判不相交 False；`evaluation_range=None` ⇒ `disjoint=None`；无真值 ⇒ `first_cp=None` | 删除函数；调用点仅 `evaluation_scenario_issues` |
| `evaluation_scenario_issues(scenario, *, implementation, changepoints, evaluation_range)` | 纯函数校验 7 码（`EvaluationScenario` 或 raw Mapping 均可）；`scenario is None` 返回 `[]` | 删除函数；`identifiability_issues` 中调用行移除即回到 B-42 十码行为 |
| `evaluation_scenario_warning(design)` / `evaluate_evaluation_scenario(...)` | 缺声明返回 `evaluation_scenario_undeclared` warning / 三态 `undeclared|pass|fail` 包装 | 同上 |
| `identifiability_issues` / `evaluate_blueprint` 可选参数 | 新增关键字 `changepoints=()`、`evaluation_range=None`；声明存在时追加 E-1 issues，缺声明补 `warnings`；旧状态机与退出类不变 | 删除参数与两处调用行；旧调用签名完全兼容 |
| `write_identifiability_report` | 仅 warnings 非空时追加 `warnings`/`warning_codes`；warnings 为空时保持原有 7 键结构 | 删除追加分支即回到原报告结构 |

## 4. TDD 红→绿记录（Step 9）

| 阶段 | 命令 | 读数 |
|---|---|---|
| **红**（先写测试，未改实现） | `python -m pytest tests/test_p380_eval_scenario_contract.py -q` | **20 failed, 1 passed**（1.13 s）：缺常量/函数 `AttributeError`、声明违反仍判 pass、报告缺 `warning_codes` |
| **绿**（实现后） | 同上 | **21 passed**（0.71 s） |
| **相关回归** | `pytest tests/test_p360_identifiability_corpus.py tests/test_p363_identifiability_gate.py tests/test_p366_identifiability_calibration.py tests/test_p367_identifiability_gate_u3.py tests/test_p368_identifiability_draft_review.py tests/test_p372_onsite_identifiability_fixes.py tests/test_p373_identifiability_execution_path.py -q` | **121 passed**（13.77 s） |
| **语料自检** | `python scripts/identifiability_corpus_check.py` | `cases=20 positive=15 negative=5 families=10 codes=10/10 violations=0` |

## 5. 低效操作排除

| 潜在低效 | 排除措施 |
|---|---|
| 每次蓝图校验重复解析/扫描 | 新逻辑只对 `design` 内嵌 mapping 做内存遍历，无 I/O、无重复 `ast.parse`；`hyperparameter_values` 路径不变 |
| 新码污染既有语料/门禁 | E-1 码用独立 `EVALUATION_SCENARIO_CODES`，不并入 `CODES`；`evaluation_scenario` 缺失时只产生 warning，不增加 issue |
| 报告 schema 破坏旧消费者 | `warnings`/`warning_codes` 仅在非空时出现；旧缺块路径报告仍为 7 键（由既有 `test_report_records_codes_without_code_bodies` 锁定） |
| 新增第三方依赖 | 无（仅 stdlib 既有模块内逻辑） |

## 6. 未覆盖与回退

- **未实施**：E-2 按族模板（阈值推导/事件提取/margin 匹配）、E-4 退化报告与诊断码、E-5 生成提示与 Stage 10 数据层完整接线；D-1..D-4 仍开放。
- **未接线点**：当前 `_code_generation.py` 调用 `evaluate_blueprint(load_blueprint, files, plan_conditions)` 未传 `changepoints`/`evaluation_range`，因此「校准区间含变点」判据需在 P-B/E-5 从数据/真值派生后传入才生效；当前已可对声明不一致（family/method/threshold source/split 相交/event extraction/E 族 alarm）在 U-3 判 fail。
- **回退**：回退 `identifiability.py` 中 E-1/E-3 新增常量/类/函数与 `identifiability_issues`/`evaluate_blueprint`/`write_identifiability_report` 的接入行、删除 `tests/test_p380_eval_scenario_contract.py` 即完全回退；无配置/schema/门禁变化。
