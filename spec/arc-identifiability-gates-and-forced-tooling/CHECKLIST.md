---
id: arc-identifiability-gates-and-forced-tooling-CHECKLIST
type: design
version: 1.6
status: accepted
date: 2026-12-16
depends: [arc-identifiability-gates-and-forced-tooling-IMPLEMENTATION]
upstream: arc-identifiability-gates-and-forced-tooling-IMPLEMENTATION
---

# 验收清单：U-1 + U-2

> **Spec 步骤**：T1。逐项绑定 E1 证据。

## 1. 功能验收

| # | 验收项 | 证据 | 结论 |
|---|---|---|---|
| C-1 | `identifiability_gaps` 把缺口分为不可补救 / 可补救 | [_experiment_design.py L142-202](../../researchclaw/pipeline/stage_impls/_experiment_design.py#L142-L202) | ✅ |
| C-2 | 缺 `controls.positive` / `controls.negative` / `baselines` / `ground_truth.*` → 不可补救 | `test_missing_control_slot_is_unrecoverable`（2 参数化）、`test_missing_baselines_is_unrecoverable`、`test_missing_ground_truth_fields_are_unrecoverable`（2 参数化） | ✅ |
| C-3 | 缺 `power.seeds` / `metric_definition.tolerance` → 仅可补救 | `test_missing_seeds_is_recoverable_only`、`test_missing_tolerance_is_recoverable_only` | ✅ |
| C-4 | B 档 → `FAILED` + `exit_class=unidentifiable` | `test_missing_controls_fails_with_unidentifiable`（集成） | ✅ |
| C-5 | A 档不变（空 plan 仍 PAUSED `schema_deficient`） | `test_rc_executor` 既有用例（248 passed 回归） | ✅ |
| C-6 | C 档不阻塞，只记 WARN + `identifiability_gaps.json` | [_experiment_design.py L580-595](../../researchclaw/pipeline/stage_impls/_experiment_design.py#L580-L595) | ✅ |
| C-7 | `unidentifiable → ExitClass.DATA` | `test_unidentifiable_maps_to_data` | ✅ |
| C-8 | DATA(65) 不被 supervisor 重试 | `test_data_is_not_retryable`；[`supervisor.py` L195](../../researchclaw/runtime/supervisor.py#L195) | ✅ |
| C-9 | 开关默认开、可关、关闭后旧 plan 放行 | `test_gate_is_enabled_by_default_and_disableable`、`test_gate_can_be_disabled_for_legacy_plans` | ✅ |
| C-10 | 生成侧三域 prompt 均请求 `controls` / `ground_truth` | [ml.py L370-379](../../researchclaw/prompts/ml.py#L370-L379)、[hep.py L501-510](../../researchclaw/prompts/hep.py#L501-L510)、[biology.py L107-116](../../researchclaw/prompts/biology.py#L107-L116) | ✅ |
| C-11 | 完整 plan 不被误拦 | `test_complete_plan_is_not_rejected_by_the_gate`、`test_complete_plan_has_no_gaps` | ✅ |
| C-12 | U-3 语料前置：20 例且 10/10 码有正例（D-6，P-364） | `python scripts/identifiability_corpus_check.py` → `cases=20 positive=15 negative=5 families=10 codes=10/10 violations=0`；`test_every_code_has_a_positive_case`、`test_uncovered_code_is_reported`；[corpus.json](../../tools/identifiability_corpus/corpus.json) | ✅ |
| C-13 | D-1 比值阈值 0.2、D-2 取 `ast_all`（P-366） | `python scripts/identifiability_calibration.py` → `D-1 points=3 interval=(0.125, 0.333333] threshold=0.2 reverse_refuted=True` / `D-2 ast_all tp=3 fp=0 fn=0` / `推荐 ast_all（达标）`；[DESIGN §11](../arc-identifiability-gates-and-forced-tooling/DESIGN.md)；`test_recommended_threshold_sits_inside_interval_with_margin`、`test_ast_all_is_perfect_on_labeled_fixtures`、`test_non_declarative_usages_are_not_reported` | ✅ |
| C-14 | U-3 十码校验器对 20 例语料逐例命中（P-367） | `pytest tests/test_p367_identifiability_gate_u3.py` **34 passed**（含 20 例参数化对账 + `test_corpus_covers_every_code` 双向锁）；[identifiability.py](../../researchclaw/pipeline/identifiability.py) | ✅ |
| C-15 | gate 注册 order=35 / `exit_class=unidentifiable`，且不扰动硬契约顺序 | `test_gate_registered_between_evidence_and_probe`、`test_contract_order_unchanged_by_the_new_gate`；[gate_registry.py](../../researchclaw/pipeline/gate_registry.py) | ✅ |
| C-16 | 声明缺失只告警、声明被违反才失败（P-348 边界） | `test_missing_block_is_undeclared_not_failure`、`test_declared_but_violated_block_fails` | ✅ |
| C-17 | 接线位置与出口类（源码级守卫） | `test_codegen_wires_the_gate_after_evidence_with_unidentifiable_exit` | ✅ |
| C-18 | U-4 草稿七字段齐备且「读不到 = None」而非 False（P-368） | `test_complete_declaration_fills_every_mechanical_field`、`test_absent_declaration_stays_undetermined_not_false`；`pytest tests/test_p368_identifiability_draft_review.py` **24 passed** | ✅ |
| C-19 | U-4 `UNIDENTIFIABLE` 缺失时记 critical 且文案禁止写成「证伪」 | `test_missing_controls_creates_unidentifiable_deficiency`（断言 suggested_fix 含 never） | ✅ |
| C-20 | U-5 三触发与「全绿不暂停」 | `test_green_run_is_not_paused`、`test_unidentifiable_deficiency_pauses_and_writes_template`、`test_negative_result_mode_alone_pauses` | ✅ |
| C-21 | U-5 未复核不得放行（载体 = 独立文件，D-3） | `test_unconfirmed_review_still_pauses`、`test_complete_review_lets_the_stage_continue`、`test_review_completeness_rejects_partial_records`（5 参数化）、`test_stage15_calls_the_gate_before_any_decision` | ✅ |
| C-22 | P-363 的 B 档曾连带打掉两个 Stage 09 用例，已修复（P-370） | 两处 plan fixture 补 `controls` / `ground_truth` 并加注释：`test_p348_metric_contract.py` 的 `_STAGE9_PLAN`、`test_stage_claim_hooks.py` 的 `_plan_yaml()`；`pytest tests/test_p348_metric_contract.py tests/test_stage_claim_hooks.py` → **55 passed**；DESIGN §10.4 | ✅ |
| C-23 | 触发面收窄：质量类缺陷不再要人工复核（P-371/F-4） | `test_minor_quality_deficiency_does_not_pause`（`few_seeds` + `bad_hyperparams` 不暂停）、`test_identifiability_deficiency_types_do_pause`（四类逐一暂停）、`test_declared_draft_gap_pauses_without_deficiency`、`test_undeclared_draft_with_no_deficiency_does_not_pause` | ✅ |
| C-24 | 输入缺失/不可读时留痕，不再静默跳过（P-371/F-2） | `test_missing_diagnosis_is_logged_not_silent`、`test_unreadable_diagnosis_is_logged_as_warning`；[_analysis.py](../../researchclaw/pipeline/stage_impls/_analysis.py) | ✅ |

## 2. 测试与回归

| 项 | 读数 |
|---|---|
| 定向 | 16 passed（0.61 s） |
| 相关回归 `test_rc_executor + test_p332 + test_p330` | **248 passed**（451.94 s） |
| 依赖 | 零新增第三方依赖 |

## 3. 与 DESIGN 的偏差（已回写）

| # | 偏差 | 处置 |
|---|---|---|
| E-1 | U-2 未改 runner | DESIGN §3.2 已订正：生产代码无 stage 级 RETRY 循环，65 天然不重试 |
| E-2 | C 档由 PAUSED 改为 WARN | DESIGN §2.2 已订正，理由为 P-348 教训（避免 strand） |

## 4. 未覆盖与风险

| # | 事项 | 处置 |
|---|---|---|
| O-1 | B 档为硬失败：现有 plan 无 controls 会导致 Stage 09 FAILED | 有意收紧；prompt 已同步请求；可用 `experiment.identifiability_gate=false` 临时放行 |
| O-2 | 三个域 prompt 已改，但**其他域变体**（如 economics / physics 非 HEP）未逐一检查 | 若存在其它 `experiment_design` prompt 变体，须在 U-3 批补 |
| O-3 | 未在真实端点验证模型是否稳定产出 `controls` / `ground_truth` | 首个现场 run 观察；若产出率低，需在 prompt 加 few-shot 或放宽 B 档 |
| O-4 | U-3 已实施（P-367）：十码 + gate order=35 + 20 例对账 | 语料前置已解除（P-364 / D-6）；D-5 落点已按 A 落地（`blueprint.identifiability`） |
| O-5 | U-3 **端到端未测**：跑通 `_code_generation` 需真实蓝图与真实生成，本批只用源码级接线守卫锁住顺序 / 出口类 / 工件名 | 首个现场 run 时核对 `identifiability_report.json` 的 `status` 与 gate 记录；若接线被重构挪位，守卫测试会红 |
| O-6 | `claim_implementation[].code_ref` 只校验「指向已交付文件」，未解析 `file:line` 可达性（findings §9.3 原始要求） | 留后续批；当前口径已在 DESIGN §4.7 记录为残余风险 |
| O-7 | D-2 的超参提取器尚未在真实 Stage-10 产物上复测（标定用的是合成夹具） | 首个现场 run 后用真实产物跑 `scripts/identifiability_calibration.py` 的对照；若出现 YAML / 环境变量 / argparse 表达则结论失效（DESIGN §11.2 kill criterion） |
| O-8 | U-5 的复核由人工填 `identifiability_review.json`；本批只保证「未确认不放行」，不保证复核质量 | 复核模板含 `attribution_legend`（A..E）与 `evidence` 锚点字段；首个现场 run 验证一次真实填写流程 |
| O-9 | U-4 的 `n_pred_zero_ratio` 依赖 `experiment_summary.json` 带 `n_pred`；两种来源（records / metrics_summary）都缺失时记 `None` | 若下游想硬性要求该读数，需先让 Stage 14 稳定产出 `n_pred`（另批） |
| O-10 | U-1 的 B 档为硬失败，其安全性依赖「生成侧稳定产出 controls / ground_truth」（同 O-3） | 现场产出率低时可用 `experiment.identifiability_gate=false` 临时放行；若长期偏低，应改 B 档为 PAUSED 而非 FAILED（见 DESIGN §2.2 与 §10.4 F-1 的归属结论） |

## 5. 回退确认

删除 `identifiability_gaps` 与 B/C 两档分支、`_STAGE_EXIT_CLASS` 一行、配置项、三处 prompt 改动与测试文件即可完全回退；A 档未改。
