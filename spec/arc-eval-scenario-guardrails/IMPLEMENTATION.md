---
id: arc-eval-scenario-guardrails-IMPLEMENTATION
type: design
version: 1.1
status: verified
date: 2026-12-16
depends: [arc-eval-scenario-guardrails-DESIGN, arc-eval-scenario-guardrails-RESEARCH]
upstream: arc-eval-scenario-guardrails-DESIGN
---

# 实施：E-1 场景声明契约 + E-3 标定区间不变量（P-380）

> **Feature**: arc-eval-scenario-guardrails（P-380 T1 实施批；P-381 增补见 §7）
> **创建日期**: 2026-12-16
> **状态**: verified（E-1/E-3 已实施 [P-380]；E-2/E-5 已实施 [P-381 §7]；E-4 未实施）
> **Spec 步骤**: Step 5-6 / Step 9
> **基于设计**: [DESIGN.md](./DESIGN.md) §3.1、§3.2、§3.3、§3.5、§4、§9、§10
> **基于调研**: [RESEARCH.md](./RESEARCH.md) §3.1.2-§3.1.3、§3.2.3、§3.2.4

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

---

## 7. P-381 增补：E-2 按场景族模板 + E-5 生成与数据层接线

> **实施批**：P-381（T1，`feat/p381-eval-scenario-templates`）。基于 DESIGN §3.2/§3.5/§10；E-4 仍留 P-C。

### 7.1 改动清单

| # | 文件 | 改动 |
|---|---|---|
| 1 | [eval_scenario_templates.py](../../researchclaw/pipeline/eval_scenario_templates.py)（新） | 纯函数 `derive_threshold`（A/B/C/D/F；E 抛 ValueError；`policy['value']` 锁定值优先）、`extract_events`（`peak_prominence`/`first_crossing`/`alarm_reset`/`window_boundary`/`none`，`warmup`/`merge_gap`/`min_separation`）、`match_events`（margin 一对一匹配，返回 tp/fp/fn/n_pred/n_true/delays/precision/recall/f1）；内联 EWMA `(λ,L)` 表（Lucas & Saccucci 1990 / shewhartr，ARL0≈370）与 CUSUM 双侧 `(ARL0,h)` 表（NIST §6.3.2.3.1 + Hawkins & Olwell，k=0.5） |
| 2 | [identifiability.py](../../researchclaw/pipeline/identifiability.py) | 审查 R-1：新增 `SCENARIO_SPLIT_MALFORMED = "evaluation_split_malformed"` 并纳入 `EVALUATION_SCENARIO_CODES`（8 码）；`evaluation_scenario_issues` 在 split 的 `calibration`/`evaluation` 存在但 `_as_closed_range` 失败时出码（不再静默跳过 E-3） |
| 3 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py) | probe 脚本新增 `_dataset_truth(ds)`：在 `dataset_shape` 步骤挂 `truth`（`changepoints`、`cal_mask`/`test_mask` 的闭区间 `[first,last]`）；外层新增 `dataset_truth(result)` 提取（缺失/旧结果返回 `{}`，不改既有 probe JSON 键） |
| 4 | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) | U-3 调用 `evaluate_blueprint` 时传入 `changepoints=probe truth["changepoints"]` 与 `evaluation_range=tuple(probe truth["test_mask"])`（缺失回 None），使 E-3 两项判据在运行期生效 |
| 5 | [shared.py](../../researchclaw/prompts/shared.py) | `architecture_planning` 第 13 条补 `evaluation_scenario` 子块要求与 YAML 示例（family/score_semantics/calibration_condition/threshold_policy/event_extraction/calibration_split）；`generate_single_file` 增第 17-19 条（族模板阈值规则、禁全序列 `median+2*std` 与评估段调参、共享 helper 单点定义、输出 `evaluation_report.json`） |
| 6 | [test_p381_eval_scenario_templates.py](../../tests/test_p381_eval_scenario_templates.py)（新） | **23 例**：derive_threshold 8 例、extract_events 6 例、match_events 3 例、模板管线 1 例、R-1 1 例、E-5 提示 1 例、probe 真值 2 例（单元 + 真实 probe）、Stage 10 端到端接线 1 例 |

### 7.2 接口与回退点

| 接口 / 行为 | 实现要点 | 回退点 |
|---|---|---|
| `derive_threshold(family, cal_scores=None, *, policy=None) -> float` | 族校验（E 抛 ValueError）；F 要求数值 value + justification_ref；`policy['value']` 数值锁定优先；C 按 chart 选 EWMA/CUSUM 公式，缺 L/h 查内联 ARL 锚点表（非 370 目标需显式 L/h）；D 用 `1-target_fpr` 分位；A/B 仅校准分位/max+margin | 删除模块与调用 |
| `extract_events(scores, *, mode, threshold, warmup=0, merge_gap=0, min_separation=0)` | 严格 `>`；平台折叠；NMS/合并；`none` 空列表；未知 mode 抛 ValueError | 同上 |
| `match_events(predicted, truth, *, tolerance)` | 真值升序贪心最近未占用预测；`tolerance` 含等号；计数与 P/R/F1 同返，`delays` 有符号 | 同上 |
| `dataset_truth(result) -> dict` | 反向扫描 `steps` 取 `truth` 映射；无则 `{}` | 删除函数 + `_code_generation` 传参恢复为空 |
| Stage 10 U-3 传参 | `changepoints` 与 `test_mask` 闭区间来自 probe；旧假 probe 无 truth → 空/None，行为同 P-380 | 删除 `_code_generation.py` 两行实参 |
| `evaluation_split_malformed` | split 区间非法（非数值/缺端点/start>end）⇒ fail（有声明且违反） | 移除常量/判据分支 |

### 7.3 TDD 红→绿记录（Step 9）

| 阶段 | 命令 | 读数 |
|---|---|---|
| **红**（先写测试） | `python -m pytest tests/test_p381_eval_scenario_templates.py -q` | collection **ImportError**（`eval_scenario_templates` 未创建，0.50 s） |
| **绿**（实现后） | 同上 | **23 passed**（4.62 s，含真实 probe + Stage 10 端到端用例） |
| **相关回归 A**（identifiability 8 文件） | `pytest tests/test_p380_eval_scenario_contract.py tests/test_p373_identifiability_execution_path.py tests/test_p360_identifiability_corpus.py tests/test_p363_identifiability_gate.py tests/test_p366_identifiability_calibration.py tests/test_p367_identifiability_gate_u3.py tests/test_p368_identifiability_draft_review.py tests/test_p372_onsite_identifiability_fixes.py -q` | **142 passed**（16.20 s） |
| **相关回归 B**（提示/入口契约 6 文件） | `pytest tests/test_data_entry_contract.py tests/test_train_entry_contract.py tests/test_monitor_input_contract.py tests/test_p340_model_output_quality.py tests/test_probe_multi_failure.py tests/test_code_agent.py -q` | **66 passed**（3.74 s） |
| **相关回归 C**（probe 7 文件） | `pytest tests/test_integration_probe.py tests/test_probe_layers.py tests/test_stage10_probe_report.py tests/test_p323_probe_monitor_construction.py tests/test_p345_probe_binding_and_adjoint_grad.py tests/test_entry_completeness.py tests/test_p301_contract_rules.py -q` | **92 passed**（10.32 s） |
| **相关回归 D**（Stage 10 代码生成 5 文件） | `pytest tests/test_p375_truncated_repair_guard.py tests/test_p377_repair_surface_guards.py tests/test_codegen_truncation.py tests/test_blueprint_yaml_repair.py tests/test_blueprint_size_budget.py -q` | **76 passed**（1.86 s） |
| **语料自检** | `python scripts/identifiability_corpus_check.py` | `cases=20 positive=15 negative=5 families=10 codes=10/10 violations=0` |

### 7.4 低效操作排除

| 潜在低效 | 排除措施 |
|---|---|
| 每个 monitor 重复推导阈值/事件/匹配 | 三函数均纯函数、无 I/O、无全局状态；`derive_threshold` 对数组只做一次 `np.std/quantile`（O(n)） |
| probe 输出膨胀 | `truth` 仅记录变点列表与两个 `[first,last]` 闭区间（O(1) 键）；只挂在既有 `dataset_shape` 步骤上，不新增步骤/文件 |
| 既有 probe/Stage 10 契约破坏 | `dataset_truth` 对缺失 truth/旧 ProbeResult 返回 `{}`；`_code_generation` 传参缺省为空/None ⇒ 行为同 P-380；相关回归 probe 92 例 + codegen 76 例通过 |
| 新增第三方依赖 | 无（`eval_scenario_templates.py` 只用 stdlib + numpy） |

### 7.5 未覆盖与回退

- **未实施**：E-4（`evaluation_report.json` 产出、退化诊断码、Stage 10 评测后接线）留 P-C；D-1..D-4 仍开放；生成侧真实 run 的 `evaluation_scenario` 产出率待 C 站部署后观察（D-1）。
- **未做**：C 站现场 run（部署 P-381 后执行）。
- **回退**：删除 `eval_scenario_templates.py` 与 `tests/test_p381_eval_scenario_templates.py`；回退 `identifiability.py` 的 `SCENARIO_SPLIT_MALFORMED` 常量/码集/判据；回退 `integration_probe.py` 的 `_dataset_truth`/`dataset_truth`；回退 `_code_generation.py` 的 import 与两行实参；回退 `shared.py` 三处提示增补；同步恢复 `test_p380` 码集合断言为 7 码。
