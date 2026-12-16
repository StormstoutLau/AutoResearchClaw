---
id: arc-identifiability-gates-and-forced-tooling-CHECKLIST
type: design
version: 1.9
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
| C-2 | 缺 `controls.positive` / `controls.negative` / `baselines` / 真值声明（顶层与 `datasets[].ground_truth` 皆空）→ 不可补救 | `test_missing_control_slot_is_unrecoverable`（2 参数化）、`test_missing_baselines_is_unrecoverable`、`test_missing_ground_truth_definition_is_unrecoverable`、`test_ground_truth_absent_everywhere_is_still_unrecoverable`（4 参数化） | ✅ |
| C-3 | 缺 `power.seeds` / `metric_definition.tolerance` / `ground_truth.ambiguity_rule` → 仅可补救 | `test_missing_seeds_is_recoverable_only`、`test_missing_tolerance_is_recoverable_only`、`test_missing_ambiguity_rule_is_recoverable_only` | ✅ |
| C-4 | B 档 → `PAUSED` + `decision=unidentifiable_design` + `plan_meta.json`（P-372 由 FAILED 订正） | `test_missing_controls_pauses_for_identifiability`（集成，断言 `plan_meta.json` 的 `missing_unrecoverable` 与 `next_action`） | ✅ |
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
| C-25 | 真值可写在 `datasets[].ground_truth`，不再误判为缺失（P-372/O-10） | `test_nested_ground_truth_counts_as_declared`、`test_field_plan_only_misses_controls`、`test_nested_truth_plan_is_not_paused_by_stage9` | ✅ |
| C-26 | BUG-12 兜底 plan 只留痕不判档（P-372） | `test_fallback_plan_is_recorded_not_gated`（断言 `outcome=identifiability_not_gated`） | ✅ |
| C-27 | `n_pred` 读数可来自 `structured_results` 与 `n_predictions` 别名（P-372/O-9） | `test_n_pred_is_read_from_structured_results`、`test_n_predictions_alias_is_accepted_in_records`、`test_structured_results_accepts_seed_list_and_singular_key`、`test_draft_carries_the_structured_reading` | ✅ |
| C-28 | Stage 09 全闭环首跑暴露的生成侧缺口已修（P-374）：三域 `experiment_design` 预算 8192；严格重试 prompt 补齐 `controls`/`ground_truth`/`metric_definition`/`power`；重试预算 8192 | [test_p374_stage09_plan_recovery.py](../../tests/test_p374_stage09_plan_recovery.py) **6 passed**；DESIGN §12.4 | ✅ |

## 2. 测试与回归

| 项 | 读数 |
|---|---|
| 定向（P-363） | 16 passed（0.61 s） |
| 相关回归（P-363） `test_rc_executor + test_p332 + test_p330` | **248 passed**（451.94 s） |
| 定向（P-372） `test_p372 + test_p363` | **30 passed**（1.12 s） |
| 相关回归（P-372） `test_p368 + test_p367 + test_p348 + test_stage_claim_hooks` | **119 passed**（2.63 s） |
| 相关回归（P-372） `test_rc_executor + test_research_plan` | **233 passed**（50.48 s） |
| 定向（P-374） `test_p374_stage09_plan_recovery.py` | **6 passed**（1.42 s） |
| 相关回归（P-374） `test_p363 + test_p372 + test_p373 + test_rc_prompts + test_hep_prompt_hygiene + test_p348 + test_stage_claim_hooks` | **135 passed**（17.32 s） |
| 依赖 | 零新增第三方依赖 |

## 3. 与 DESIGN 的偏差（已回写）

| # | 偏差 | 处置 |
|---|---|---|
| E-1 | U-2 未改 runner | DESIGN §3.2 已订正：生产代码无 stage 级 RETRY 循环，65 天然不重试 |
| E-2 | C 档由 PAUSED 改为 WARN | DESIGN §2.2 已订正，理由为 P-348 教训（避免 strand） |
| E-3 | B 档由 FAILED 改为 PAUSED（P-372） | DESIGN §2.2 已订正；现场 2/2 真实 plan 缺 controls，硬失败等于把「计划早于 prompt」升级成丢 run |
| E-4 | `ambiguity_rule` 由 B 档降 C 档、真值接受 `datasets[].ground_truth`（P-372） | DESIGN §2.2/§2.3 已订正；只读顶层会把现场已声明的真值误判成缺失 |

## 4. 未覆盖与风险

| # | 事项 | 处置 |
|---|---|---|
| O-1 | B 档为硬失败：现有 plan 无 controls 会导致 Stage 09 FAILED | 有意收紧；prompt 已同步请求；可用 `experiment.identifiability_gate=false` 临时放行 |
| O-2 | 三个域 prompt 已改，但**其他域变体**（如 economics / physics 非 HEP）未逐一检查 | 若存在其它 `experiment_design` prompt 变体，须在 U-3 批补 |
| O-3 | 未在真实端点验证模型是否稳定产出 `controls` / `ground_truth` | **P-374 现场读数（2026-12-16）**：主调用 4096 截断 → 严格重试只回 8 键 → U-1 B 档 PAUSED（96.1 s；DESIGN §12.4）。已修：三域预算 8192 + 重试 prompt 补齐可识别性键；产出率需在修复后重跑中复测 |
| O-4 | U-3 已实施（P-367）：十码 + gate order=35 + 20 例对账 | 语料前置已解除（P-364 / D-6）；D-5 落点已按 A 落地（`blueprint.identifiability`） |
| O-5 | U-3 **端到端未测**：跑通 `_code_generation` 需真实蓝图与真实生成，本批只用源码级接线守卫锁住顺序 / 出口类 / 工件名 | **P-372 现场核验（产物面）**：真实 `architecture_spec.json` 仅 `['files','metric']` ⇒ `undeclared`（不 strand）；补声明后门判 `fail` 并命中 3 条真实 `hyperparam_drift` ⇒ 判据与真实漂移对得上。**P-373 执行面**：用真实 `_execute_code_generation`（桩 LLM + 合成健康项目）三态回归验证 —— 声明一致 `pass`→`grant`、违反 `FAILED`+`unidentifiable` 且无 `grant`、无声明 `warn`→`grant`；顺序 `evidence < identifiability < grant`（`test_p373_identifiability_execution_path.py` **4 passed**）。**P-374 现场首跑（2026-12-16）**：从 Stage 09 起（新 run `p373-onsite-s09-10`）在 U-1 处 96.1 s 即 PAUSED（主调用 4096 截断 → 严格重试只回 8 键 → 缺 controls），Stage 10 未启动；生成侧缺口已修（DESIGN §12.4），U-3 真实 LLM 现场读数仍待修复部署后重跑 |
| O-6 | `claim_implementation[].code_ref` 只校验「指向已交付文件」，未解析 `file:line` 可达性（findings §9.3 原始要求） | **P-372 复核仍未修**：`main.py:99999` 通过校验，只有缺文件被抓（DESIGN §12.1）。登记后续批，本批不动 |
| O-7 | D-2 的超参提取器尚未在真实 Stage-10 产物上复测（标定用的是合成夹具） | **P-372 已用真实产物复测**：55 条声明 / 30 个名字、`HYPERPARAMETERS` 30/30 命中、3 处双真值、0 处 YAML/env/argparse ⇒ D-2 结论维持，kill criterion 未触发（DESIGN §12.2） |
| O-8 | U-5 的复核由人工填 `identifiability_review.json`；本批只保证「未确认不放行」，不保证复核质量 | **P-372 现场核验**：真实 run 无 `experiment_diagnosis.json` ⇒ 记 INFO 跳过；模板 10 键、空/半填不放行、填齐放行均通过。真实人工填写待 Stage 15 首次发生 |
| O-9 | U-4 的 `n_pred_zero_ratio` 依赖 `experiment_summary.json` 带 `n_pred`；两种来源（records / metrics_summary）都缺失时记 `None` | **P-372 实测更糟**：真实读数写成 `n_predictions` 且落在 `structured_results.conditions[].seed_N`，原实现恒 `None`。本批加第三条读取路径 + 别名（C-27） |
| O-10 | U-1 的 B 档为硬失败，其安全性依赖「生成侧稳定产出 controls / ground_truth」（同 O-3） | **P-372 实测 2/2 真实 plan 缺 controls**（真值嵌在 `datasets[]`）；已改为 B 档 PAUSED + 真值形状容忍 + 兜底 plan 不判档，人工补 controls 后可 resume（C-25/C-26，DESIGN §2.2） |

## 5. 回退确认

删除 `identifiability_gaps` 与 B/C 两档分支、`_STAGE_EXIT_CLASS` 一行、配置项、三处 prompt 改动与测试文件即可完全回退；A 档未改。
