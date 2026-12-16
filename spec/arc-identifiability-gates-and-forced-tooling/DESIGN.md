---
id: arc-identifiability-gates-and-forced-tooling-DESIGN
type: design
version: 1.10
status: verified
date: 2026-12-16
review: P-362 D-4 独立 pass（2026-12-16，机械复核 22 项 + 发现 F-1..F-7，P1/P2 已并入修订；见 §10）；P-364 机械同步（语料 16→20、D-5/D-6 状态回填，无设计变更）；P-366 补 §11 标定记录（D-1 阈值 0.2、D-2 取 ast_all，均带实测读数与 kill criterion）；P-367 U-3 实施记录见 §4.7；P-368 U-4/U-5 实施记录见 §5.5 / §6.1（D-3 裁决为独立复核文件）；P-370 补 §10.4 异构复核记录（F-1 归属订正为 P-363 并以 fixture 修复）；P-371 按 §10.4 的 F-2/F-4 裁决收窄触发面并补齐跳过留痕（§6.1 第 6/7 行）
depends: [arc-identifiability-gates-and-forced-tooling-RESEARCH, arc-identifiability-preflight-findings-RESEARCH, arc-identifiability-corpus-CHECKLIST, arc-tool-events-ledger-CHECKLIST]
upstream: arc-identifiability-gates-and-forced-tooling-RESEARCH
---

# 设计：可识别性门禁的五个可回退单元

> **Spec 步骤**：T1 的设计步（本批只落 DESIGN，零代码；实施分 U-1..U-5 逐批进行）。
> **输入**：RESEARCH §4-§5（机制）、findings §9.2/§9.3（声明 schema 与 10 条规则）、[语料 20 例](../../tools/identifiability_corpus/corpus.json)、[tool_events 账本](../arc-tool-events-ledger/DESIGN.md)。
> **裁决约束**：B-42 §9 / §9.2（Q-1 三分、Q-2 不恢复 metric 硬门、Q-3′ 两维、Q-4 独立账本、Q-5 草稿+复核）+ findings §4（7 条修订）+ Q-3′ S1 已实施。

## 1. 单元切分

| 单元 | 内容 | 依赖 | 可独立回退 |
|---|---|---|---|
| **U-1** | Stage 09 三档判据（整体残缺 / 缺不可补救项 / 缺可补救项） | 无 | 是（删三档分支即回到现状） |
| **U-2** | `exit_class=unidentifiable` 出口类（字符串级 → `ExitClass.DATA`） | U-1 | 是（删映射即回退） |
| **U-3** | Stage 10 忠实度门（复用 preflight 骨架 + 新码族） | U-2（失败时用该出口类） | 是（gate 注册项可单独摘除） |
| **U-4** | Stage 14 机械草稿（挂 `experiment_diagnosis` + 新 deficiency 类） | 无 | 是 |
| **U-5** | Stage 15 复核前置（未复核不得进 Stage 16） | U-4 | 是 |

实施顺序：**U-1 → U-2 → U-3 → U-4 → U-5**。U-1/U-2 是 U-3 的前提（失败时要有正确出口），U-4/U-5 可与前三者并行。

## 2. U-1：Stage 09 三档判据

### 2.1 现状（已核）

`_experiment_design.py` L432-497：

- `_required_any = ("baselines", "proposed_methods", "ablations")`（**不含对照**）
- L438 `if not any(_normalized.values())` → PAUSED `schema_deficient`（整体残缺）
- L475 `if _metric_gap` → 写 `metric_declaration.json` + WARN（P-348 Q1）

### 2.2 目标判据

| 档 | 触发 | 出口 |
|---|---|---|
| **A 整体残缺** | `baselines` / `proposed_methods` / `ablations` 全空，或解析失败 | 维持 `PAUSED` + `decision=schema_deficient`（**不变**） |
| **B 缺不可补救项** | 计划有内容，但缺 `controls.positive`、`controls.negative`、`baselines`，或顶层与 `datasets[].ground_truth` 都没有真值声明 | **`PAUSED` + `decision=unidentifiable_design` + `plan_meta.json`**（P-372 订正：原定 `FAILED` + `exit_class=unidentifiable`） |
| **C 缺可补救项** | 缺 seed 数 / 容差标定 / 近失规则 / 字段格式 | **记录 WARN + `identifiability_gaps.json`**（实施订正：原定 PAUSED `design_incomplete`，但生成侧尚不稳定产出这些字段，PAUSED 会让每条 run 都要人工介入；沿用 P-348 的「缺失只记 WARN」原则） |

> **P-372 订正（O-10 现场核验）**：C 站 `~/arc-runs/g7-baseline-p346` 与 `p343` 的
> `stage-09/exp_plan.yaml` 顶层只有 `baselines/datasets/metrics/objectives/proposed_methods/topic`，
> **没有 `controls`**；真值写在 `datasets[0].ground_truth`（`true_changepoint_time` /
> `true_transition_window` / `false_alarm_control_window`），且没有 `ambiguity_rule`。
> 按 P-363 口径两者都判 B 档 `FAILED`（各 4 项不可补救）——即「用旧 prompt 跑出来的计划一律死在
> Stage 09」。因此 B 档改为 PAUSED：拒绝继续的语义不变，但允许人工补 `controls`（或关开关）后
> resume，不再丢弃整条 run；同时真值判据改为形状容忍、`ambiguity_rule` 降 C 档。
> BUG-12 兜底 plan 只留痕不判档（占位设计缺 controls 属构造性事实，判档会把「LLM 输出 YAML
> 失败」升级成暂停）。

**判据顺序**：A → B → C（A 优先，避免把生成缺陷误判为设计缺陷）。

### 2.3 数据来源

按 findings §9.2 的 schema，从 `exp_plan.yaml` 读取：

| 字段 | 缺失/非法时的档位 |
|---|---|
| `controls.positive` / `controls.negative`（含 `condition_ref` 与 `expected_direction`） | B |
| `baselines[]`（`condition_ref`） | B |
| `ground_truth.definition`（顶层；或任一 `datasets[].ground_truth` 非空） | B（P-372：接受嵌套形态——现场两个 run 都写在这里） |
| `ground_truth.ambiguity_rule` | C（P-372：与 tolerance 同类，可在分析期补齐） |
| `power.seeds` | C |
| `metric_definition.tolerance` | C |
| `metric_definition.detection_target` | C（**不升级为 B**，因 metric 存在性已有 Stage 12 兜底，见 B-42 §9.1 Q2-C1） |

### 2.4 与既有行为的关系

- `_metric_contract_gap`（P-348）保持 WARN，**不并入 B 档**（B-42 §9.1 Q2-R1/R2）。
- `_required_any` 的三个键保留在 A 档；**新增 `controls` 与 `ground_truth` 到 B 档**，不改 A 档语义。
- `hitl_guidance.md` 的整计划重写（L657-680）仍生效，但**重写后须再走一次三档判据**（现状是重写后不再校验）——这是本单元新增的一处约束。
- BUG-12 兜底 plan（`fallback_hypotheses` / `fallback_topic`）**不判档**（P-372）：写
  `plan_meta.json` 的 `outcome=identifiability_not_gated` 留痕，然后按既有降级路径继续。
  理由：占位设计没有 controls 是构造性事实，判档只会把「LLM 输出 YAML 失败」变成第二次惩罚。

### 2.5 回退

删除 B/C 两档分支与新增字段读取，恢复单一 `_required_any` + `_metric_gap` 分支。A 档本身未改，故删除后行为与 P-348 后一致。

### 2.6 生成侧改动（评审 F-1，P1 —— 本节为 U-1 的必要组成）

> **评审发现（F-1）**：Stage 09 设计 prompt 的 Required keys 是 `objectives, datasets, baselines, proposed_methods, ablations, metrics, risks, compute_budget`（[`prompts/ml.py` L370-371](../../researchclaw/prompts/ml.py#L370-L371)；biology 变体同构），**不请求 controls / ground_truth / power**。若只做校验侧（§2.2-§2.3），**每条 run 都会命中 B 档 fail-fast** —— 恰好重演 P-348「硬门 strand 每个 run」的教训。

因此 U-1 必须同时改生成侧：

| # | 改动 | 说明 |
|---|---|---|
| G-1 | 设计 prompt 增请求 `controls: {positive, negative}` 与 `ground_truth: {definition, ambiguity_rule}` | 与既有 `metric:` 硬要求（P-332）同构；域变体（ml / biology / economics …）同步 |
| G-2 | `exp_plan.yaml` schema 扩展上述字段 | 即 findings §4 F-5 建议的「扩展既有产物」路线；**该建议仍未裁决**，实施前须确认（见 §9 D-5） |
| G-3 | 预算交互：controls 占用条件名额的处置按 findings §14.2 **方案 A**（不占名额、单独计时、裁剪保护名单） | 与 `_max_conditions` 裁剪器的冲突已在 findings 量化 |

**裁决依赖**：G-1/G-2 是 U-1 实施的**前置**；若用户否决扩展 exp_plan（倾向新建 `identifiability/design.json`），则 §2.3 的数据来源改为读新文件，其余判据不变。

## 3. U-2：`unidentifiable` 出口类

### 3.1 字符串级

`exit_class="unidentifiable"`，映射 `ExitClass.DATA`（65，不重试）。

| 改动点 | 内容 |
|---|---|
| `researchclaw/runtime/exit_codes.py` L64-76 | `_STAGE_EXIT_CLASS` 增 `"unidentifiable": ExitClass.DATA` |
| 事件白名单 / 前端常量 | **评审 F-6 已证实：前端（`frontend-legacy/` 等）无任何 `exit_class` 引用** ⇒ 无前端常量需同步；仅需同批补映射单测（共同约束的「事件白名单」项据此落定为「无改动面」） |
| `stage_verdict.py` L174-218 | 聚合已含 `exit_class` 字段，无需改结构；`explain` 输出自动带出 |

### 3.2 禁止自动 RETRY（实施订正：无需改动）

> **落地取证（P-363）**：`is_retryable` 只在 [`supervisor.py` L195](../../researchclaw/runtime/supervisor.py#L195) 使用且只认 `RETRYABLE_CODE`(75)；`advance(...RETRY)` 仅在 [`test_rc_stages.py` L220](../../tests/test_rc_stages.py#L220) 被调用，**生产代码无 stage 级 RETRY 循环**（`executor.py` L734 只用 `advance(...START)`）。
>
> 因此**不需要**在 runner 侧加跳过判据：`unidentifiable → DATA → 65`，而 `is_retryable(65) == False`，天然不重试。本单元只落映射一行 + 用测试锁定「DATA 不可重试」这一行为（`test_data_is_not_retryable`）。

### 3.3 验收

| 项 | 判据 |
|---|---|
| 映射正确 | `classify_result` 对 `unidentifiable` 返回 `ExitClass.DATA`，worker exit code 65 |
| 不重试 | 构造 `unidentifiable` 的 FAILED，runner 不发 RETRY（U-1 已于 P-372 改 PAUSED；该路径现由 U-3 的 Stage 10 失败使用） |
| 旧行为不变 | 其他 `exit_class` 的映射与重试策略零变化 |

### 3.4 回退

删除映射一行与 runner 的跳过判据；`exit_class` 字符串本身可留存（未登记时走 `classify_error` 回退）。

## 4. U-3：Stage 10 忠实度门

### 4.1 复用骨架

`stage10_preflight.py`：`PreflightIssue(code, detail, file)` + `CODES` frozenset + `validate_stage10_candidate` + `introduced_preflight_issues` + `write_preflight_report`。

新增码族（前缀 `identifiability_`），与 findings §9.3 的 10 条规则一一对应：

| 码 | 判据 | 数据来源 |
|---|---|---|
| `identifiability_control_missing` | controls 缺失 | 声明 |
| `identifiability_control_not_in_plan` | `condition_ref` 不在 `exp_plan` 条件集 | `exp_plan.yaml` |
| `identifiability_baseline_not_in_plan` | 同上（baseline） | 同上 |
| `identifiability_ground_truth_undefined` | `definition` / `ambiguity_rule` 为空 | 声明 |
| `identifiability_tolerance_scale_mismatch` | `tolerance` 与 `min_observable_effect` 之比超阈值 | 两个数值 |
| `identifiability_threshold_uncalibrated` | `constant_justified` 无 `justification_ref`，或 `calibration_source` 非法 | 声明 |
| `identifiability_split_overlap` | 两段区间相交或 `disjoint=false` | 声明 |
| `identifiability_hyperparam_drift` | `design_value != code_value` | 声明 + AST 常量 |
| `identifiability_claim_unimplemented` | `code_ref` 不可达或 `consistent=false` | `file:line` 可达性 |
| `identifiability_metric_undefined` | `detection_target` 缺失（**metric 本身缺失时只 WARN**） | 声明 |

### 4.2 门禁位置

新 gate `identifiability` 注册到 `gate_registry.py`（`order` 取 35，介于 `evidence`(30) 与 `probe`(40) 之间），`severity=critical`，`exit_class=unidentifiable`。

**不做**：不替代 `alignment` / `evidence` / `probe`（B-39 结论不变）；不引入 LLM-as-judge。

### 4.3 语料对账

用 `tools/identifiability_corpus/corpus.json` 的 20 例做离线参数化测试：每例的 `expected_codes` 必须与校验器输出一致（正例命中、负例为空）。这是 G-E 语料的**首个消费者**。

**评审 F-3（P2）**：语料正例只覆盖 10 条码中的 **6 条**；`identifiability_control_not_in_plan` / `identifiability_baseline_not_in_plan` / `identifiability_ground_truth_undefined` / `identifiability_claim_unimplemented` 四条**无正例**。§4.3 的「16 例全部命中」不能证明这四条码的实现正确。处置：U-3 实施批须把语料扩至 **20 例**（每码 ≥1 正例）并同步更新 findings §12.2 与自检器的计数声明（见 §9 D-6）。

> **已闭环（P-364 / D-6）**：语料已扩至 **20 例**（15 正 + 4 负 + 1 clean），10/10 码有正例；findings §12.2 与自检器计数同步；`scripts/identifiability_corpus_check.py` 新增 **C-7** 码覆盖门（无正例的码报红）与 `codes=10/10` 读数。U-3 的语料前置解除。

### 4.4 层级关系（评审 F-5 澄清）

U-1（Stage 09）与 U-3（Stage 10）对 `control_missing` / `control_not_in_plan` 等码**有意双查**：Stage 09 验**计划**（exp_plan 是否设计了对照，fail-fast 挡在最便宜处），Stage 10 验**声明与实现的对账**（声明引用的条件是否真在条件集里、阈值是否有标定来源）。两层的数据来源与失败出口不同（B 档 PAUSED vs preflight FAILED），属防御性纵深而非重复实现。

### 4.5 声明产物的产出方（评审 F-2，P1 —— 待裁决 D-5）

U-3 的判据读「声明」（thresholds / calibration_split / hyperparams / claim_implementation），但**谁产出该声明**在本设计初版未定义。按 findings §9.4 E-D3 的三分级：

| 级 | 字段 | 产出方 |
|---|---|---|
| D 确定性 | 条件集、`code_value`、`code_ref`、split 实际区间 | **不得由 LLM 填**——由校验器从代码 / `exp_plan` / attempt 记录读取 |
| L 模型填 + 交叉验证 | `calibration_source`、`justification_ref`、`design_value`、`claim_implementation[].claim` | Stage 10 蓝图/单文件 prompt 增请求，写盘前由 U-3 交叉验证 |
| X 禁止 | 「已标定」「已对齐」「split 不相交」的**结论位** | 只能由校验器计算，schema 不设 LLM 可写字段 |

落点须先裁决（§9 D-5）：**A** 扩展蓝图 schema（`blueprint.identifiability`）随 `_write_canonical_blueprint` 落盘 / **B** 新建 `stage-10/identifiability.json`（与 F-5「不新建并行文件」的建议冲突，需用户裁决）/ **C** 只从代码静态提取（放弃 L 级字段，覆盖面降为 D 级可判项）。

### 4.6 回退

从 `gate_registry.py` 摘除 gate 注册项，`validate_stage10_candidate` 不再调用新码族函数；语料与自检器保留（无运行时引用）。

### 4.7 实施记录（P-367）

| # | 落地内容 | 位置 |
|---|---|---|
| 1 | 十码校验器纯函数 `identifiability_issues(design, implementation, plan_conditions, code_values, sources)`；`literal_declarations` / `hyperparameter_values` 落地 D-2 的全模块字面量提取；`TOLERANCE_RATIO_THRESHOLD = 0.2` 落地 D-1 | [identifiability.py](../../researchclaw/pipeline/identifiability.py) |
| 2 | gate 注册 `identifiability`：order=35、severity=critical、`exit_class=unidentifiable`；**不进** `CONTRACT_GATE_ORDER`（那是硬契约流水线的顺序声明，本门为附加层且失败出口类不同） | [gate_registry.py](../../researchclaw/pipeline/gate_registry.py) |
| 3 | 声明落点 = **D-5=A**：`blueprint.identifiability`。`_write_canonical_blueprint` 原样 dump 整个 dict ⇒ **落盘函数零改动**、不新建并行文件 | `code_agent.py`（零 diff） |
| 4 | 生成侧：`architecture_planning` prompt 增第 13 条要求 + YAML 示例（controls / baselines / ground_truth / metric_definition / min_observable_effect / implementation） | [shared.py](../../researchclaw/prompts/shared.py) |
| 5 | 接线：证据门通过后、grant 之前调用；违反 ⇒ `FAILED` + `exit_class=unidentifiable` + `identifiability_report.json` | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py) |
| 6 | 条件集按 **D-7** 由 `plan_conditions(exp_plan)` 取 `baselines ∪ proposed_methods ∪ ablations`；解析失败 ⇒ 空集 ⇒ **跳过**引用判据（读不到计划 ≠ 计划没声明） | [identifiability.py](../../researchclaw/pipeline/identifiability.py) |

**fail-closed 边界**：蓝图无 `identifiability` 块 ⇒ `undeclared` ⇒ gate 记 `warn`，**不失败**（P-348：生成侧尚不可靠产出该块，按缺失判红会 strand 每条 run）。有块且被违反 ⇒ 硬失败。

**对账读数**：20 例语料逐例命中；`test_corpus_covers_every_code` 双向锁住「语料有正例 ⇔ 判据有实现」，防止再加码时只改一侧。

**残余风险**：① **端到端未测**——跑通 `_code_generation` 需真实蓝图与真实生成，本批以源码级接线守卫（顺序 + 出口类 + 工件名）代替，登记 CHECKLIST O-5；② D-2 提取器尚未在真实产物上复测（§11.2 的 kill criterion 仍然有效）；③ `claim_implementation[].code_ref` 目前只校验「指向已交付文件」，未解析 `file:line` 可达性（findings §9.3 的原始要求），留后续批补。

## 5. U-4：Stage 14 机械草稿

### 5.1 复用而非新写

`experiment_diagnosis.py` 已有：14 类 `DeficiencyType`（含 `no_baseline` / `bad_hyperparams` / `identical_conditions`）、11 个检查（含 `near_random_accuracy`）、`to_dict()`、`PaperMode.NEGATIVE_RESULT`。

### 5.2 改动

| # | 内容 |
|---|---|
| 1 | `DeficiencyType` 增 `UNIDENTIFIABLE = "unidentifiable"`（对照缺失 / 无基线 / 真值未定义） |
| 2 | 新增 `_check_identifiability(diag, summary, plan)`：按 findings §9.3 的码族做**机械判定**，只填字段不落结论 |
| 3 | `diagnose_experiment` 增加 `identifiability` 入参（声明 JSON），无则只做「无法判定」标记 |
| 4 | 输出新增 `identifiability_draft` 段：`controls_present` / `baselines_present` / `ground_truth_defined` / `n_pred_zero_ratio` / `threshold_sources` / `split_disjoint` / `hyperparams_aligned` |

### 5.3 关键约束（Q-5）

- 草稿**只填机械可判字段**，每项带路径或读数；
- **A/B/C/D/E 归因结论不得由草稿落定**（交 Stage 15）；
- `E` 必须写「不可判定」，禁止转写为「idea 被证伪」。

### 5.4 回退

删除新增 deficiency 类与 `_check_identifiability` 调用；`identifiability_draft` 段默认缺省，下游按可选处理。

### 5.5 实施记录（P-368）

| # | 内容 | 位置 |
|---|---|---|
| 1 | `DeficiencyType.UNIDENTIFIABLE` + `ExperimentDiagnosis.identifiability_draft`（已进 `to_dict()`） | [experiment_diagnosis.py](../../researchclaw/pipeline/experiment_diagnosis.py) |
| 2 | `_check_identifiability` 填七字段：读不到一律 `None`（**不用 `False` 冒充「已判定的缺失」**）；`n_pred_zero_ratio` 同时支持 `records` 与 `metrics_summary` 两种来源并回写读数；`split_disjoint` 由区间**实算**，不采信自报的 `disjoint` | 同上 |
| 3 | 确定缺失（controls / baselines / `ground_truth.definition`）⇒ `UNIDENTIFIABLE` (critical)，`suggested_fix` 明写「空结果意味着不可判定，绝不是 idea 被证伪」 | 同上 |
| 4 | `diagnose_experiment(identifiability=...)` 透传；runner 从 `stage-10*/architecture_spec.json` 的 `identifiability` 块取值，缺失则草稿保持 `undeclared` | [runner.py](../../researchclaw/pipeline/runner.py) `_run_experiment_diagnosis` |

## 6. U-5：Stage 15 复核前置

| # | 内容 |
|---|---|
| 1 | Stage 15 读取 `identifiability_draft`（U-4 产出） |
| 2 | **复核触发范围（评审 F-4 收窄；P-371 再收窄）**：仅当存在**可识别性相关** deficiency（`unidentifiable` / `no_conditions` / `no_baseline` / `identical_conditions` / `synthetic_data`）、或草稿 `status=declared` 且三项之一为 `False`（`draft_gap`）、或 `PaperMode ∈ {negative_result, preliminary_study}` 时 → `PAUSED`（`decision=awaiting_identifiability_review`）。**质量类缺陷（种子不足 / 超参 / 崩溃 / 超时）不触发**；**全绿草稿不暂停**（否则每条 run 都要人工复核，成本不可接受） |
| 3 | 复核记录由 `reviewer_model` + 人工确认写入 `identifiability_review.json`（含归因结论 A..E 与证据锚点） |
| 4 | 未复核不得进入 Stage 16 |

**不做**：不自动生成归因结论（Q-5 明确否决全自动）。

### 6.1 实施记录（P-368）

| # | 内容 | 位置 |
|---|---|---|
| 1 | `_identifiability_review_gate` 在 `_execute_research_decision` **最前**执行（先于 agent-mode 分支，否则 collider/biology/stat 模式会漏判）；三触发（`unidentifiable` deficiency / `deficiencies` 非空 / `mode ∈ {negative_result, preliminary_study}`）；**全绿不暂停** | [_analysis.py](../../researchclaw/pipeline/stage_impls/_analysis.py) |
| 2 | **D-3 裁决 = 独立文件** `run_dir/identifiability_review.json`。理由：`stage_verdict` 属 Stage 18/20 的论文判审语义，混用会让「论文评审」与「可识别性复核」两套结论互相覆盖 | 同上 |
| 3 | 记录须 `confirmed=true` + `attribution ∈ A..E` + ≥1 条 `evidence` 锚点；未齐备 ⇒ `PAUSED`（`decision=awaiting_identifiability_review`）⇒ 未复核无法进入 Stage 16 | 同上 |
| 4 | 首次触发写**待填模板**（归因留空，不代填）；每次触发写 `stage-15/identifiability_review_state.json` 记录 triggers / reason / 草稿快照 | 同上 |
| 5 | 不提供绕过开关（`--auto-approve` 亦不绕过，§7）；不自动生成归因（Q-5） | 同上 |
| 6 | **P-371（F-4）** 触发面由「任意 `deficiencies` 非空」收窄为 `_IDENT_TRIGGER_DEFICIENCIES` 五类 + `draft_gap`。原口径会让 `INSUFFICIENT_SEEDS`（severity=minor）也停下整条流水线等人工写复核，与防 strand 取向冲突 | 同上 |
| 7 | **P-371（F-2）** 输入缺失时**留痕**：无 `experiment_diagnosis.json` 记 `info`（agent-mode 沙箱按设计跳过 Stage 14 诊断），文件不可读或非对象记 `warning`。原实现静默 `return None`，运维无法区分「放行」与「从未生效」 | 同上 |

## 7. 与既有约束的一致性

| 约束 | 本文档的处置 |
|---|---|
| 零新增依赖 | U-1..U-5 只用 stdlib 与现有模块 |
| 不改 evidence 失败语义 | U-3 是**新增 gate**，不修改 `evidence` gate |
| 不使用 BLOCKED_APPROVAL 做硬门 | U-1/U-5 用 PAUSED，U-3 用 FAILED+DATA（`--auto-approve` 不绕过） |
| metric gap 保持 WARN | U-1 §2.3 明确 `detection_target` 缺失只进 C 档 |
| 判据机械可复核 | 每码都有确定数据来源，无 LLM 判审 |
| 可独立回退 | 每单元 §x.4/§3.4 已写回退方式 |

## 8. 实施顺序与批次建议

| 批次 | 单元 | 档位 | 验收 |
|---|---|---|---|
| 下一批 | U-1 + U-2 | T1 | Stage 09 三档有测试；**生成侧 prompt 扩展（§2.6）同步落地**；`unidentifiable` 映射与不重试有用例 |
| 再下一批 | U-3 | T1 | 语料已扩至 20 例（D-6，P-364）后全部命中；声明产物落点按 D-5 裁决实现；Stage 10 全套回归绿 |
| 并行可行 | U-4 | T1 | 草稿字段齐备；`E` 不被写成「证伪」 |
| 依赖 U-4 | U-5 | T1 | 未复核 → PAUSED；复核后放行 |

## 9. 未决

| ID | 事项 |
|---|---|
| D-1 | ~~`tolerance_scale_mismatch` 的「比值阈值」取值~~ → **已标定（P-366）**：`tolerance / min_observable_effect` 的判红阈值 **T = 0.2**（规则 `ratio < T` 判红）；可行区间 `(0.125, 0.3333]` 由语料标定点夹出，反向读法已被机械反射证。见 §11.1 |
| D-2 | ~~`hyperparam_drift` 的 `code_value` 提取范围~~ → **已标定（P-366）**：取 **`ast_all`**（全部 `*.py` 的模块级赋值 / 类属性 / 字典字面量，仅字面量）。夹具实测 recall 1.0 / fp 0，`main_py` 仅 0.333。见 §11.2 |
| D-3 | ~~U-5 的复核记录载体~~ → **已裁决（P-368）= 独立文件** `identifiability_review.json`：`stage_verdict` 属 Stage 18/20 的论文判审语义，混用会让两套结论互相覆盖。见 §6.1 |
| D-4 | ~~本 DESIGN 尚未经独立 pass 评审~~ → **已完成**（见 §10） |
| D-5 | ~~声明落点（扩展蓝图 schema vs 新建并行文件）~~ → **已裁决 = A**：取扩展蓝图 schema（`blueprint.identifiability`），随 `_write_canonical_blueprint` 落盘，不新建并行文件；U-1 生成侧已按此实施（P-363） |
| D-6 | ~~语料 16→20（F-3，U-3 前置）~~ → **已完成**（P-364）：补四条无正例码各 1 正例至 20 例，findings §12.2 与自检器计数同步，自检器新增 C-7 码覆盖门（10/10） |
| D-7 | **条件集的机械定义**（F-7）：`exp_plan.yaml` 无独立 `conditions` 键 ⇒ 条件集 = `baselines ∪ proposed_methods ∪ ablations` 的名称并集，U-1/U-3 实施批按此实现 |

## 10. 独立评审记录（D-4，2026-12-16）

> 按 P-342 Step 4 / P-347 §10 先例执行：机械复核矩阵 + 发现分级 + 就地修订。评审后本文件 v1.0 → v1.1，status → verified。

### 10.1 机械复核矩阵（22 项，全部 PASS）

| 组 | 检查 | 结果 |
|---|---|---|
| A 锚点（10） | `_experiment_design` L432（`_required_any`）/ L438（整体残缺分支）/ L475（metric WARN）/ L657-680（hitl 重写）；`exit_codes` L64-76 无 `unidentifiable`；`stages` L334-341 RETRY 分支存在；`gate_registry` evidence=30 / probe=40 且 order=35 空闲；`experiment_diagnosis` 14 类 + 11 检查（含 `near_random_accuracy`）；`_code_generation` L3213-3216 evidence 失败硬 `raise`；`prompts/ml.py` L370-371 Required keys 清单 | 10/10 |
| B 符号与不存在性（4） | `advance()` 签名收 `status` 而非 `StageResult`（runner 侧禁 RETRY 的前提成立）；`_STAGE_EXIT_CLASS` 无 `unidentifiable`（U-2 必要性成立）；`ToolCallRecord.elapsed_ms` 已由 P-361 加好（U-4 草稿可读）；前端全部 js/html **无 `exit_class` 引用**（F-6） | 4/4 |
| C 可追溯（3） | U-3 十码与 findings §9.3 一一对应；语料计数与 findings §12.2 一致（评审时 16 例，P-364 后 20 例）；U-4 输出字段与 §5.3 的 Q-5 约束一致 | 3/3 |
| D 依赖（2） | U-3 依赖 U-2（映射先存在）；U-5 依赖 U-4（草稿先存在） | 2/2 |
| E 一致性（3） | §7 六约束对账完整；Q-2-C1（metric 不入 B 档）在 §2.3 落实；Q-5（否决全自动）在 §5.3/§6 落实 | 3/3 |

### 10.2 发现与处置（2×P1 + 3×P2 + 2×P3，全部闭环）

| ID | 级 | 发现 | 处置 |
|---|---|---|---|
| F-1 | P1 | Stage 09 prompt 不请求 controls / ground_truth / power ⇒ 只做校验侧则**每条 run 命中 B 档 fail-fast**（重演 P-348「硬门 strand」） | **已并入 §2.6**：生成侧 prompt + `exp_plan` schema 扩展为 U-1 必要组成，落点依赖 D-5 裁决 |
| F-2 | P1 | U-3 的「声明」产物（thresholds / calibration_split / hyperparams / claim_implementation）**产出方未定义**；且 findings §4 F-5（挂载既有产物，不新建并行文件）仍未裁决 | **已并入 §4.5**：按 E-D3 三分级列产出方（D 禁 LLM / L 模型填+交叉验证 / X 禁止），落点 A/B/C 待 D-5 裁决 |
| F-3 | P2 | 语料正例只覆盖 10 码中的 **6 条**；`control_not_in_plan` / `baseline_not_in_plan` / `ground_truth_undefined` / `claim_unimplemented` 无正例 ⇒ 「16 例全部命中」无法证明这四条码正确 | **已闭环（P-364）**：语料扩至 20 例（15 正 + 4 负 + 1 clean），10/10 码有正例；findings §12.2 与自检器计数同步；自检器新增 C-7 码覆盖门 |
| F-4 | P2 | §2.2 B 档触发列表漏 `ground_truth`（与 §2.3 表不一致） | **已修正 §2.2** |
| F-5 | P2 | U-5 复核触发范围未定义 —— 全绿草稿也会暂停 ⇒ 每条 run 都要人工复核 | **已收窄 §6**：仅 unidentifiable / 有 deficiencies / 负结果模式时暂停 |
| F-6 | P3 | U-2「事件白名单 / 前端常量」改动面未定 | **已证实前端无 `exit_class` 引用**，§3.1 落定为「无改动面，仅补映射单测」 |
| F-7 | P3 | 「条件集」机械定义未写明（`exp_plan.yaml` 无独立 `conditions` 键，现状是三列表裁剪） | **登记 D-7**：条件集 = 三列表名称并集 |

### 10.3 评审结论

设计成立；F-1 是唯一会**阻断实施**的发现（不修则 U-1 上线即全量 fail-fast），已通过 §2.6 把生成侧纳入 U-1 范围并挂 D-5 裁决。其余发现为一致性修正与覆盖面补齐，均已就地合并。U-1 的批次验收（§8）已按评审结论更新。

> **P-364 机械同步**：§10.2 的 F-3 已闭环（语料 16→20，10/10 码有正例），D-5/D-6 状态回填至 §9；本文件内容未发生设计变更，仅计数与状态同步。

### 10.4 异构复核记录（P-370，P-362..P-369 分支）

> 由另一模型对 P-362..P-369 做独立审查（全量 pytest + 机械复核矩阵 + 基线对照）。以下为复核结论与**对复核意见本身的订正**。

| 复核项 | 裁决 | 依据 / 处置 |
|---|---|---|
| F-1：U-1 的 B 档打掉 2 个既有用例 | **成立，但归属与定性需订正** | 用 `git worktree add --detach HEAD`（不含 P-369）复跑，两例**同样失败** ⇒ 引入者是 **P-363**，非 P-369；且两例原意是 metric 契约，不是「P-348 反 strand 契约」。修法 = 补 fixture 声明（P-370），非放宽 B 档、非改断言 |
| F-2：U-5 在 agent 模式静默跳过 | 成立，影响被高估 | 缺口在数据层（`runner.py` L1363 跳过诊断）；且门无诊断文件时静默 `return None`、无日志，运维无法察觉——静默才是真问题，留后续批 |
| F-3：断网覆盖不完整 | 成立（属**声明过宽**，非实际出网） | `test_trends` 自行 patch 了 `_fetch_arxiv`，今日无泄漏；已把 C-7 从「单元测试不出网」收敛为「三个文献源客户端不出网」，并在 O-2 列明未覆盖路径 |
| F-4：U-5 对 `minor` 缺陷也暂停 | 成立，属设计取舍失当 | `INSUFFICIENT_SEEDS` 为 `minor` 却会暂停整条流水线；触发应只认 `unidentifiable` 或草稿缺项。留后续批 |
| F-5：测试写共享文献缓存 | 成立，但归因不准 | `test_rc_literature` 的 `oalex-ok` 条目在 P-369 之前就已写入 ⇒ 属既有问题被加剧；缓存仅在源失败时读取，无数据丢失 |
| F-6：Stage 04 未传 `deadline_s` | 成立 | `_literature.py` L447-456 传了 `sources` 未传预算。留后续批 |
| F-7：`_search_budget` 无法表达「不检索」 | 成立（P3） | `if sources:` 使空元组回落默认源。留后续批 |

**基线对照方法**（本批复用）：`git worktree add <dir> HEAD` 得到不含未提交改动的独立副本，先校验 `researchclaw.__file__` 指向副本，再复跑争议用例。这是把「新引入 / 既有」分开的唯一可靠测法，避免只凭错误性质推断。

## 11. 标定记录（P-366）

> 动手前 D-1 / D-2 都是「需要实测才能定」的经验问题。本批**不改管线代码**，只做只读标定：`scripts/identifiability_calibration.py` + `tools/identifiability_calibration/hyperparam_fixtures/`（3 组带标签夹具）+ `tests/test_p366_identifiability_calibration.py`（12 例）。

### 11.1 D-1：`tolerance_scale_mismatch` 的比值阈值

标定点取自语料中同时声明 `metric_definition.tolerance` 与 `min_observable_effect` 的三例（由 `expected_codes` 决定该点是否应判红）：

| 用例 | tolerance | min_observable_effect | 比值 | 应判红 |
|---|---|---|---|---|
| `metric-target-scale-mismatch` | 3 | 24 | 0.125 | 是 |
| `metric-target-aligned` | 8 | 24 | 0.3333 | 否 |
| `clean-all-green` | 8 | 24 | 0.3333 | 否 |

- **可行区间**：规则写成 `ratio < T` 判红时，T 必须大于每个判红点、不大于每个不判红点 ⇒ `T ∈ (0.125, 0.3333]`。
- **方向反射证**：若写成 `ratio > T` 判红，需 `T < 0.125` 且 `T ≥ 0.3333`，无解 ⇒ 该读法被机械排除（不是靠人解释）。
- **取值**：几何中点 0.2041 取整到 **0.2**，两侧余量分别 1.6× / 1.67×（近似对称）。
- **kill criterion**：新标定点若落在 `(0.125, 0.3333)` 内，则阈值无解，须重标定并把该点写入本节。
- **语义依据**：p346 实况是 gradual ramp 宽 24 而 `cp_tolerance=3`，落在 ramp 尾部的正确检出被判非法（RESEARCH §2.2）。故「容差远小于信号尺度」是错配方向。

### 11.2 D-2：`hyperparam_drift` 的 `code_value` 提取范围

夹具三组：`s1-real-p346`（main.py 的 `HYPERPARAMETERS` 覆盖 300 vs 设计 2000；`hidden_dim` 32/24 两套真值分居 main.py 与 models.py；config.py 的默认值 2000/32 与设计一致）、`s2-non-declarative`（由 `x.shape` 推出的值、函数默认参数、模块级循环变量、`None` 占位）、`s3-class-attribute`（超参为 `trainer.py` 的类属性 24，main.py 里只有一条 `hidden_dim=24` 日志字符串）。

| 策略 | tp | fp | fn | precision | recall |
|---|---|---|---|---|---|
| `main_py`（只读 main.py 模块级） | 1 | 0 | 2 | 1.0 | **0.333** |
| `ast_all`（全 `*.py`，仅字面量） | 3 | 0 | 0 | 1.0 | **1.0** |

- **取 `ast_all`**：漏掉的两处（models.py 的 `HIDDEN_DIM`、trainer.py 的类属性）正是 p346「两套真值并存」的形态；`main_py` 即便精度满分也只有三分之一的召回。
- **误报由过滤而非靠运气挡住**：只认模块作用域与类体的 `Assign` / `AnnAssign`；函数体、循环目标、`self.x = ...` 一律不计；右值必须 `ast.literal_eval` 可得且非 `None`；字典字面量按键展开。字符串内容（日志里的 `hidden_dim=24`）天然不参与。
- **残余风险（P-372 已复核，订正一处事实）**：早前记为「仓内没有真实 Stage-10 产物（p346 的 `stage-10/` 未落盘）」，**该表述不准确**——产物在 C 站 `~/arc-runs/g7-baseline-p346/stage-10/`（`experiment/{config,data,main,methods,models}.py`），只是不在本仓。夹具仍是按该形态合成的 S1 证据，但 P-372 已用真实产物复测，读数见 §12.2：30/30 键命中、3 处双真值、0 处非字面量配置机制 ⇒ **本条结论维持**，`ast_all` 不需要扩。

## 12. 现场核验（P-372）

> 取证面：C 站（`seaviv`，`<C_STATION_HOST>`）`~/arc-runs/g7-baseline-p346`（Stage 09/10/12 齐全，
> `checkpoint.last_completed_stage=12`，Stage 14/15 未跑）与 `~/arc-runs/g7-baseline-p343`（Stage 09）。
> 只读 scp 到本机临时目录后复跑判定函数，仓内无改动。

### 12.1 O-5..O-10 读数

| 项 | 现场读数 | 处置 |
|---|---|---|
| O-5 | 真实 `architecture_spec.json` 顶层仅 `['files','metric']`，无 `identifiability` ⇒ `undeclared`（只告警、不 strand）；把计划默认值写成声明后门判 `fail` 并给出 3 条 `hyperparam_drift` | 产物面已验证；**执行面由 P-373 用真实 `_execute_code_generation`（桩 LLM + 合成健康项目）三态验证**：声明一致 `pass`→`grant`、违反 `FAILED`+`unidentifiable` 且无 `grant`、无声明 `warn`→`grant`；顺序 `evidence < identifiability < grant`（见 `arc-identifiability-execution-path`）。真实 LLM 现场 run 仍为观察项 |
| O-6 | `main.py:99999` 通过校验，只有「文件不在交付集」被抓（`code_ref.split(":",1)[0]`） | 未修，登记 O-2 |
| O-7 | 5 个真实文件 55 条声明 / 30 个名字；`HYPERPARAMETERS` **30/30** 命中；`argparse` / `os.environ` / `getenv` / `yaml` / `json.load` 命中 **0**；3 处双真值（`hidden_dim` 32/24、`n_symbols` 6/3、`n_train_steps` 2000/300） | 标定结论维持，D-2 闭环 |
| O-8 | 真实 run 无 `experiment_diagnosis.json` ⇒ 记 INFO 后跳过；模板 10 键，空/半填不放行，填齐放行 | 机制可用；真实填写待 Stage 15 首次发生 |
| O-9 | 真实 `experiment_summary` 226 个指标键、**0 个**含 `n_pred`、无 `records`；读数在 `structured_results.conditions[].seed_N.n_predictions` ⇒ 原实现恒 `None` | 本批修：第三条读取路径 + `n_predictions` 别名 |
| O-10 | 两个真实 plan 都判 4 项不可补救（`controls.positive/negative` + `ground_truth.definition/ambiguity_rule`）⇒ B 档硬失败；真值嵌在 `datasets[0].ground_truth` | 本批修：形状容忍 + `ambiguity_rule` 降 C + B 档改 PAUSED + 兜底不判档 |

### 12.2 关键形态（逐字取自现场）

- `stage-09/exp_plan.yaml` 顶层键：`['baselines','datasets','metrics','objectives','proposed_methods','topic']`（p346 与 p343 一致）。
- `datasets[0].ground_truth` 键：`['false_alarm_control_window','true_changepoint_time','true_transition_window']`。
- `stage-12/runs/sandbox/_project_1/results.json`：`conditions` → `seed_0..2` → `n_predictions`；
  顶层无 `n_pred`，`metrics_summary` 无 `n_pred` 子串。

### 12.3 本批未覆盖

- O-5 的**真实 LLM** 现场 run 未做（执行面已由 P-373 用真实函数 + 桩 LLM 覆盖：三态、落盘、顺序、出口类；剩余只是生成侧 LLM，不是门本身）；O-8 的真实人工填写仍待一次真实 run。本轮只证明「输入面不误判、门可达且被执行、判据对得上真实漂移」。
- O-6 的行号解析未在本批改，仍按「只验文件存在」口径运行。

### 12.4 P-374 续报：Stage 09→10 全闭环首跑（U-1 现场命中）

- 2026-12-16 在 C 站跑 `~/arc-runs/p373-onsite-s09-10`（p346 副本，清空 stage-09/10；`--from-stage EXPERIMENT_DESIGN --to-stage CODE_GENERATION`，源码树 = main）：Stage 09 在 96.1 s 后 `PAUSED`（`unidentifiable_design`，`missing_unrecoverable=controls.positive/controls.negative/ground_truth.definition`，`missing_recoverable=power.seeds/metric_definition.tolerance`，`received_keys` 仅 8 个列表键），Stage 10 未启动。
- 现场成因：主调用在 `max_tokens=4096` 被截断（`finish_reason=length`、`completion_tokens=4096`、73.76 s；`experiment_design` 三个域 bank 均未声明预算，落回 `LLMClient` 默认 4096）→ BUG-12 严格重试 prompt 只列 8 个列表键（未含 `controls`/`ground_truth`）→ 重试 plan 必然缺可识别性键 → U-1 B 档 PAUSED。
- 处置（P-374，`arc-stage09-plan-recovery`）：三域 `experiment_design` prompt 声明 `max_tokens: 8192`；`_strict_yaml_retry_prompt` 要求 12 键并给出 `controls`/`ground_truth`/`metric_definition`/`power` 形状；重试预算 4096→8192。U-1/U-3 判据与 D-7 不变。
- 仍未做：修复部署后重跑 Stage 09→10 以获得 Stage 10 的 U-3 真实 LLM 现场读数（见 CHECKLIST O-5）。
