---
id: arc-stage10-identifiability-condition-keys-RESEARCH
type: design
version: 1.1
status: verified
date: 2026-12-20
depends: [arc-stage10-config-contract-and-probe-config-IMPLEMENTATION, arc-stage10-config-contract-and-probe-config-CHECKLIST, arc-stage10-config-contract-and-probe-config-RESEARCH]
upstream: arc-stage10-config-contract-and-probe-config-CHECKLIST
---

# 调研：Stage 10 可识别性门禁条件标识符命名规范化缺失——C-19 现场失败链根因与机制缺口

> **Feature**: arc-stage10-identifiability-condition-keys（P-397 根因立项调研批，T3 / Layer-0；S1 缺陷型；零生产代码 / 零门禁 / 零新依赖；后续设计/实施留后续批）
> **创建日期**: 2026-12-20
> **状态**: verified（Step 1-2 根因调研完成；机制设计见 [DESIGN.md](./DESIGN.md)，U-1..U-4 裁决见 DESIGN §8）
> **Spec 步骤**: Step 1-2（根因调研；设计草案见 DESIGN.md，实施留后续 T1 批）
> **上游**: [P-396 CHECKLIST §7 C-19 现场复验](../arc-stage10-config-contract-and-probe-config/CHECKLIST.md#7-c-19-现场复验记录2026-12-20)

---

## 1. 调研目标

**核心问题**：

1. 在 P-396 部署后的 C 站现场复验（`p396-onsite-stage10`，后续批 C-19）中，Stage 10 已越过 C-18 的 `probe_contract`（`integration_probe.json` `ok=true`），但最终以 `exit_class=unidentifiable` 失败于 `identifiability` 门禁。**为什么 `identifiability` 报出 `identifiability_control_not_in_plan` 与 `identifiability_baseline_not_in_plan` 共 4 条问题，而生成代码与 `results.json` 显示计划中的 6 个条件全部已实现并已执行？**
2. 这条新失败链的直接根因、放大器与责任层分别是什么？为什么既有 P-363/P-367/P-372/P-374/P-381/P-396 等机制与测试没有覆盖“计划自然语言条件名 ↔ 蓝图/代码 snake_case 条件 ID”的命名规范差异？
3. 面向后续设计/实施，最小且不破坏既有 fail-closed 语义的处理边界是什么？哪些只应做局部归一化，哪些需要统一的条件键/别名契约，哪些应明确拒绝？

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 | 查询 / 对象 |
|------|------|------------|
| 仓内 Read / Grep / Python | 审计 `identifiability.plan_conditions`、`identifiability_issues` 的成员判据、`_code_generation.py` 的调用点、蓝图/实验设计提示词、Stage 10 对齐条件提取与 P-367 既有测试（E1） | [identifiability.py](../../researchclaw/pipeline/identifiability.py)、[stage10_alignment.py](../../researchclaw/pipeline/stage10_alignment.py)、[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py)、[shared.py](../../researchclaw/prompts/shared.py)、[ml.py](../../researchclaw/prompts/ml.py)、[_experiment_design.py](../../researchclaw/pipeline/stage_impls/_experiment_design.py)、[test_p367_identifiability_gate_u3.py](../../tests/test_p367_identifiability_gate_u3.py) |
| C 站只读取证（ssh + 只读拷贝） | 读取 `p396-onsite-stage10` 的 `stage_verdict.json`、`identifiability_report.json`、`architecture_spec.yaml`、`stage-09/exp_plan.yaml`、生成 `experiment/main.py`、`experiment/results.json`、`integration_probe.json`、`codegen_diag.json`、`late_rewrite_guard.json`、`repair_trace.jsonl` 与日志（E1）；只读，不修改原 run | `p396-stage10.log`、`stage-10/identifiability_report.json`、`stage-10/architecture_spec.yaml`、`stage-09/exp_plan.yaml`、`stage-10/experiment/{main,config,data}.py`、`stage-10/experiment/results.json`、`stage-10/integration_probe.json` |
| 本地重放（Python 只读） | 用现场 `exp_plan.yaml` + `architecture_spec.yaml` 在本地重放 `plan_conditions`/`identifiability_issues` 与 slug 归一化对照，确认 4 条 issue 可复现及 slug 覆盖边界（E1） | 现场 `exp_plan.yaml`、`architecture_spec.yaml`；本仓 `identifiability.py` |
| 外部锚点（复用，不新增检索） | 复用 P-394 RESEARCH §3.2 已核验的 S-4（SWE-agent）、S-8（CRITIC）、S-11（bug taxonomy）作为设计取舍旁证，不替代 §3.1 内部 E1 根因证据 | [P-394 RESEARCH §3.2](../arc-stage10-entry-completion-repair/RESEARCH.md#32-外部案例锚点) |

> 说明：C 站地址在文档中记作 `<C-STATION-HOST>`，不落私网 IP；本批只读取 C 站产物，未修改原 run 目录。

### 2.2 调研范围

- **时间范围**: 2026-12-19 23:11:19–2026-12-20 00:06:04 CST 的 C-19 现场产物（部署 `origin/main` commit `06bcc16`，含 P-396）与当前 `origin/main` 代码基线
- **领域**: Stage 09 `exp_plan.yaml` 条件命名、Stage 10 蓝图 `conditions`/`identifiability` 条件引用、`identifiability.plan_conditions`/`identifiability_issues` 成员判据、生成代码 `REGISTRY` 与 `results.json` 条件集合、相关提示词与既有 P-367 测试
- **排除**: Stage 10 模型/监测算法质量、实验统计显著性、Stage 11–15；不改 P-396 S-1/S-2/S-3；不改退出码/门禁/CI/配置结构/第三方依赖；不引入模糊语义匹配

### 2.3 调研档位（S0 / S1 / S2）

- **档位**: **S1 缺陷型**（根因由 C-19 现场 E1 产物、本地重放与当前源码直接确定）
- **最小来源**: 内部 E1 ≥2 条；**实际**: C-19 现场只读证据（`stage_verdict.json`、`identifiability_report.json`、`architecture_spec.yaml`、`stage-09/exp_plan.yaml`、生成 `main.py`、`results.json`、`integration_probe.json`、`codegen_diag.json`、`late_rewrite_guard.json`、`repair_trace.jsonl`、`p396-stage10.log`）＋本仓源码/既有单测锚点＋本地只读重放
- **豁免说明**: 本批为 S1 缺陷型，根因由内部 E1 闭合；不新增外部检索。§3.2 仅复用 P-394 已核验的 3 条外部设计锚点，不把外部锚点当作 C-19 根因证据。

### 2.4 降级链

| 目标通道 | 实际走到 | 结果 |
|---------|---------|------|
| C 站现场（ssh 只读） | 读取 `p396-onsite-stage10` 的 outcome、identifiability、probe、guard、repair 与生成代码/结果 | 命中（见 §3.1）；原 run 未改 |
| 本仓（Read/Grep/Python） | 核对 `plan_conditions`、`identifiability_issues`、调用点、提示词、双份条件提取逻辑与 P-367 测试 | 全部命中（见 §3.1.4） |
| 本地重放 | 使用现场 `exp_plan.yaml` + `architecture_spec.yaml` 复现 4 条 issue 与 slug 归一化边界 | 命中（见 §3.1.5） |
| 外部锚点（复用） | 读取 P-394 RESEARCH §3.2/§5.1 已核验条目 | 命中（复用 3 条，未新增检索） |

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 计划条件提取 | 现有 `identifiability.plan_conditions`（[identifiability.py](../../researchclaw/pipeline/identifiability.py#L369-L386)，P-363/P-367） | 低 | 仓内已有、PyYAML | **后续评估复用**；需注意另一份 `stage10_alignment._plan_conditions` 存在语义差异 |
| 引用成员校验 | 现有 `identifiability_issues`（[identifiability.py](../../researchclaw/pipeline/identifiability.py#L896-L911)，P-367） | 低 | 仓内已有 | **后续评估复用**；保持既有错误码与 fail-closed 语义 |
| 字符串归一化 | Python stdlib `re` / `unicodedata`（如需） | 零 | 标准库、可离线 | **自研窄归一化**；只在后续需要时用，不引入第三方模糊匹配库 |
| 显式别名/映射 | 蓝图 YAML 字段（后续设计决定字段形态） | 低 | 仓内已有 YAML/JSON 契约 | **待设计评估**：显式映射优先，拒绝无约束模糊匹配 |
| 外部库（fuzzywuzzy/RapidFuzz/语义嵌入匹配） | 第三方依赖 | 中 | 违背零新依赖；且语义相似≠同一条件，存在错配风险 | **拒绝** |

## 3. 调研发现

### 3.1 C-19 现场失败链与内部 E1 证据

#### 3.1.1 `p396-onsite-stage10` 关键读数（只读）

> 现场：`<C-STATION-HOST>`，部署树 `~/arc-p396-src`（`origin/main` commit `06bcc16`，无 `.git` 的 `git archive` 包），run `~/arc-runs/p396-onsite-stage10`，日志 `p396-stage10.log`（2026-12-19 23:11:19–2026-12-20 00:06:04 CST，3286.6 s / 52,242,731 tokens）。对比基线：`p395-onsite-stage10` 7657.4 s 失败于 `probe_contract`；`p396-onsite-stage10` 已越过 probe/entrypoint/evidence，仅在 `identifiability` 门禁失败。

| 项 | 现场读数 |
|---|---|
| Stage 10 结果 | `status=failed`, `exit_class=unidentifiable`, `elapsed_sec=3286.6`, `tokens=52,242,731`, `decision=proceed` |
| 最终错误 | `identifiability gate failed: identifiability_baseline_not_in_plan; identifiability_control_not_in_plan` |
| Gates | `alignment=pass`, `metric_scan=pass`, `smoke=pass`, `probe=pass`, `entrypoint=pass`, `evidence=pass`, `identifiability=fail`（唯一失败门禁） |
| Probe | `integration_probe.json` `ok=true`；`import_modules`、`data:get_dataset`、`dataset_shape`、`train:train_model` 及全部 monitor 步骤通过；P-396 部署自检 `S1_ENABLED True / S2_ENABLED True / S3_ENABLED True` |
| P-396 S-1 | 本轮生成 `config.py` 定义旧名 `class Config`，`data.py` 使用 `config.seed`；probe 通过，未触发 `ExperimentConfig` 发现分支，但旧 `_ProbeConfig` 缺 `seed` 未复现 |
| P-396 S-2 | `late_rewrite_guard.json` 显示 Review 第 1/2 轮由既有 `syntax_regression`/`symbol_regression` 拒绝 `data.py`/`main.py`；未出现 `config_contract_regression`，S-2 分支未触发 |
| P-396 S-3 | `codegen_diag.json`：`exec_fix.ran=true, ok=true, iterations=1, phase=initial`；无 `review_rollback`（本轮无 Review 改动通过后的 revalidation 失败场景），S-3 未触发 |
| Repair | `repair_trace.jsonl`：`accepted=[main.py, models.py, monitors.py]`, `rejected=[config.py, data.py]`, `last_reason=truncated`, `rounds=4`；ablation repair 亦 `truncated=true` |
| Identifiability | `identifiability_report.json`：`status=fail`, `issue_count=4`, `codes=[identifiability_baseline_not_in_plan, identifiability_control_not_in_plan]`；4 条分别为 `controls.positive`、`controls.negative`、`cusum`、`ewma` |

#### 3.1.2 现场时间线（E1）

| 时间（CST）/ 产物 | 事件 / 读数 | 关键事实 |
|---|---|---|
| 2026-12-19 23:11:19 → 23:14:06 | 启动 Stage 10 并完成第一阶段 | 日志记录 `stage-10` 启动、code search/上下文准备并进入蓝图/代码生成；P-396 部署自检已确认三开关为 True |
| 2026-12-19 23:54:20 前后 | CodeAgent 生成/Review 结束 | `CodeAgent: 12 LLM calls, 1 sandbox runs, score=1.00`；`codegen_diag.json` 显示初始 sandbox `code runs OK`（`exec_fix.iterations=1`）；`late_rewrite_guard.json` 拒绝 Review 迟到重写 `data.py`/`main.py`（既有语法/符号判据） |
| 2026-12-19 23:55 → 23:58 | Deep quality / repair cycle | 发现 7 critical code issues（含 `get_dataset` 等）；项目级 repair 多轮截断，接受 `main.py/models.py/monitors.py`，拒绝 `config.py/data.py`；`last_reason=truncated`、`rounds=4` |
| 2026-12-20 00:03 → 00:06:04 | 后续 probe/门禁与收口 | `integration_probe.json` `ok=true`；随后 ablation 修复仍截断；最终 `identifiability_report.json` 4 条 issue 触发 `identifiability` gate fail，`stage_verdict` `status=failed, exit_class=unidentifiable` |

#### 3.1.3 条件集合证据：6 个条件全部已实现并执行

**Stage 09 `exp_plan.yaml`（原始条件名）**：

- `baselines`: `CUSUM`、`EWMA`
- `proposed_methods`: `tau-KL coarse screening`、`Frechet adjoint state changepoint detector`、`hierarchical drift monitor`
- `ablations`: `remove tau-KL coarse screening`、`remove Frechet adjoint state detector`、`use Euclidean embedding instead of Frechet`
- `controls.positive.condition_ref`: `tau-KL coarse screening`
- `controls.negative.condition_ref`: `remove tau-KL coarse screening`

**Stage 10 `architecture_spec.yaml`（蓝图条件名）**：

`conditions` 6 项为：

- `tau_kl_coarse_screening`
- `remove_tau_kl_coarse_screening`
- `remove_frechet_adjoint_state_detector`
- `euclidean_embedding_instead_of_frechet`
- `cusum`
- `ewma`

`identifiability.controls.positive.condition_ref` = `tau_kl_coarse_screening`，`controls.negative.condition_ref` = `remove_tau_kl_coarse_screening`，`baselines` = `cusum`、`ewma`。

**生成 `experiment/main.py` 与 `results.json`**：

- `main.py` 的 `REGISTRY` 使用上述 6 个蓝图条件 ID：`tau_kl_coarse_screening`、`remove_tau_kl_coarse_screening`、`remove_frechet_adjoint_state_detector`、`euclidean_embedding_instead_of_frechet`、`cusum`、`ewma`；
- `main.py` 运行时打印 `REGISTERED_CONDITIONS:` 并遍历 `REGISTRY` 全部条件；
- `experiment/results.json` 的 `conditions` 键包含全部 6 个条件，且每个条件均有 `seed_0/1/2` precision、`mean`、`std`。

**结论**：`identifiability_report.json` 报出的 4 条 `not_in_plan` **不代表计划条件未实现或未运行**；实际 6 个条件均存在、可执行且有结果。

#### 3.1.4 代码缺口审计（本仓当前基线 E1）

| 缺口 | 事实与锚点 | 对 C-19 失败链的作用 |
|---|---|---|
| **G-1 `identifiability.plan_conditions` 只抽取原始字符串，不做规范化或映射** | [identifiability.py L369-L386](../../researchclaw/pipeline/identifiability.py#L369-L386)：读取 `exp_plan` 的 `baselines/proposed_methods/ablations`，经 `_refs` 直接返回 `list[str]`；不做 casefold、空白/连字符折叠、τ/tau、slug 或别名映射 | `plan_conditions` 返回 `CUSUM`、`EWMA`、`tau-KL coarse screening`、`remove tau-KL coarse screening` 等原始名称，与蓝图 snake_case ID 精确字符串不相等 |
| **G-2 `identifiability_issues` 对 controls/baselines 做精确成员判断** | [identifiability.py L896-L911](../../researchclaw/pipeline/identifiability.py#L896-L911)：`if ref not in conditions` 直接产出 `CONTROL_NOT_IN_PLAN`/`BASELINE_NOT_IN_PLAN`；没有基于蓝图 `conditions` 或规范键的等价解析 | `tau_kl_coarse_screening`/`remove_tau_kl_coarse_screening`/`cusum`/`ewma` 全部不在原始自然语言集合中，4 条 issue 全部触发，最终 gate fail `unidentifiable` |
| **G-3 蓝图提示词/示例鼓励 snake_case，却只口头要求 condition_ref“出现在 plan 中”** | [shared.py L973-L993](../../researchclaw/prompts/shared.py#L973-L993) §13 只要求 `condition_ref` also appears in the plan；同文件 blueprint 样例 [L1152-L1161](../../researchclaw/prompts/shared.py#L1152-L1161) 却使用 `positive_control`/`negative_control`/`baseline_name` 占位；[ml.py L372-L390](../../researchclaw/prompts/ml.py#L372-L390) 命名要求示例为 `rim_agent`/`monolithic_gru`/`no_sleep_ablation` 等 snake_case；[_experiment_design.py L265-L267](../../researchclaw/pipeline/stage_impls/_experiment_design.py#L265-L267) 重试提示同样只重复“a name that also appears in ...” | 模型生成 Stage 09 自然语言名称后，在 Stage 10 蓝图 generation 中自然地把条件 ID 规范化为代码/dict 友好 snake_case；没有强制“逐字复制 plan 名称”或要求输出显式 plan↔ID 映射，命名漂移不可避免 |
| **G-4 蓝图与代码之间没有 plan 原始名称 ↔ 条件 ID 的显式映射契约** | 蓝图 `conditions` 条目只有 `name/class/description`（样例见 [shared.py L1148-L1151](../../researchclaw/prompts/shared.py#L1148-L1151)）；`identifiability` 只引用条件 ID；代码 `REGISTRY` 与 `results.json` 使用条件 ID；全链路没有 `plan_ref`/alias 字段或校验 | Stage 10 内部（蓝图 conditions ↔ identifiability refs ↔ code `REGISTRY` ↔ results.json）完全自洽，因此 probe/代码运行通过；但一旦回到 Stage 09 plan 做精确对账即断裂 |
| **G-5 两份 `plan_conditions` 实现并存且语义不同** | [identifiability.py L369-L386](../../researchclaw/pipeline/identifiability.py#L369-L386) `plan_conditions` 读 `baselines ∪ proposed_methods ∪ ablations`；[stage10_alignment.py L164-L195](../../researchclaw/pipeline/stage10_alignment.py#L164-L195) 另有一条 `_plan_conditions` 递归寻找嵌套 `conditions` 键；现场 `exp_plan.yaml` 无嵌套 `conditions` 键，对齐侧得到空集并跳过 `condition_count_low`，identifiability 侧得到 8 个原始名称并判红 | 条件“真值源”不单一；即使后续加归一化，若只改其中一份会留下另一个盲区；需要在后续设计明确统一/复用边界 |
| **G-6 既有 identifiable 测试只覆盖精确小写名称，未覆盖真实命名漂移** | [test_p367_identifiability_gate_u3.py L52-L77](../../tests/test_p367_identifiability_gate_u3.py#L52-L77) 使用 `positive_control`/`negative_control`/`arima` 与完全相同的 plan condition 列表，仅额外覆盖空条件集跳过；P-367 语料未覆盖 `CUSUM`/`EWMA`、`tau-KL` 连字符、自然语言带空格、蓝图 snake_case 与 plan 原始名共存等形态 | 机制缺口长期未被单测发现；需要后续为 case/空白/连字符/τ-tau/显式别名/无匹配 fail-closed 添加红→绿测试 |
| **G-7 P-396 三单元与 C-19 根因无直接关系** | 现场 `config.py` 使用旧名 `Config` 且 `data.py` 读取 `config.seed`，probe pass；`late_rewrite_guard.json` 无 `config_contract_regression`（Review 迟到重写已被既有语法/符号守卫拒绝）；`codegen_diag.json` 无 `review_rollback` 且 `exec_fix.ok=true`；部署自检三开关 True | 本轮不是 P-396 S-1/S-2/S-3 回归；C-19 是独立的标识符规范化机制缺口 |

#### 3.1.5 本地只读重放（E1）

使用从现场只读复制的 `stage-09/exp_plan.yaml` 与 `stage-10/architecture_spec.yaml`，在当前 `origin/main` 代码上本地重放：

```text
plan_conditions:
  ['CUSUM', 'EWMA', 'tau-KL coarse screening',
   'Frechet adjoint state changepoint detector', 'hierarchical drift monitor',
   'remove tau-KL coarse screening', 'remove Frechet adjoint state detector',
   'use Euclidean embedding instead of Frechet']

blueprint conditions:
  ['tau_kl_coarse_screening', 'remove_tau_kl_coarse_screening',
   'remove_frechet_adjoint_state_detector', 'euclidean_embedding_instead_of_frechet',
   'cusum', 'ewma']

identifiability_issues:
  identifiability_control_not_in_plan | controls.positive
  identifiability_control_not_in_plan | controls.negative
  identifiability_baseline_not_in_plan | cusum
  identifiability_baseline_not_in_plan | ewma
```

进一步用简单 slug 归一化（小写、非字母数字折叠为 `_`）重放：

- `tau-KL coarse screening` → `tau_kl_coarse_screening`（匹配蓝图）
- `remove tau-KL coarse screening` → `remove_tau_kl_coarse_screening`（匹配蓝图）
- `CUSUM` → `cusum`（匹配蓝图）
- `EWMA` → `ewma`（匹配蓝图）
- 但 `use Euclidean embedding instead of Frechet` → `use_euclidean_embedding_instead_of_frechet`，与蓝图 `euclidean_embedding_instead_of_frechet` **不一致**（蓝图省略了 `use ... instead of ...`）。

因此：

1. 仅做 slug 归一化可消除本条失败链当前 4 条引用问题（controls 2 + baselines 2），但**不能覆盖所有 plan/blueprint 条件名消融改写形态**；
2. 需要将“归一化”与“显式别名/映射”作为后续设计必须区分的两个层次，而不是用模糊语义匹配悄悄放过不匹配。

### 3.2 外部锚点复用与边界

> 本批为 S1 缺陷型，不新增外部检索；以下锚点均复用 [P-394 RESEARCH §3.2](../arc-stage10-entry-completion-repair/RESEARCH.md#32-外部案例锚点) 已核验条目，仅用于支撑后续设计取舍，不替代 §3.1 的内部 E1 根因证据。

| 编号 | 来源（P-394 已核验） | 关键事实 | 对后续设计的映射与边界 |
|---|---|---|---|
| S-4 | [SWE-agent arXiv:2405.15793](https://arxiv.org/abs/2405.15793) | 编辑器集成确定性 linter 反馈，无效编辑被丢弃并提示重试 | 支持用确定性规范/校验代替仅靠模型自检；边界：本仓是静态门禁对账，不引入代理循环 |
| S-8 | [CRITIC arXiv:2305.11738](https://arxiv.org/abs/2305.11738) | 外部工具验证后再修正；无外部反馈的自我修正收益有限 | 支持后续把“plan ↔ blueprint 条件身份对齐”做成确定性校验/映射，而非只改提示词要求模型写一致；边界：不改变门禁 fail-closed 触发条件 |
| S-11 | [What's Wrong with Your Code arXiv:2407.06153](https://arxiv.org/abs/2407.06153) | 语法通过≠语义/契约正确，契约与运行时错误常来自命名/接口假设不一致 | 支持将这类“跨阶段标识符契约漂移”视为独立缺陷类别，补充精确命名测试；边界：不把这当作模型能力问题 |

### 3.3 空白点总结

1. **标识符规范化空白**：Stage 09 `exp_plan` 条件名保持自然语言/大小写混合（`CUSUM`、`tau-KL coarse screening`），Stage 10 蓝图/代码改用 snake_case 条件 ID，但 `identifiability.plan_conditions` 与 `identifiability_issues` 只做精确字符串匹配，没有 canonical key 或显式映射。
2. **提示词契约与 schema 示例自相矛盾**：提示词口头要求 `condition_ref` 出现在 plan，但蓝图示例/命名要求示例都鼓励 snake_case 占位；缺少“逐字复制”或“显式 plan_ref”约束，模型合理归一化即导致门禁失败。
3. **条件真值源分裂**：`identifiability.plan_conditions`（baselines/proposed/ablations 原始名称）与 `stage10_alignment._plan_conditions`（递归找 `conditions` 嵌套键）并存，语义不同；后续不能只修一处。
4. **测试空白**：既有 P-367 语料与单测只覆盖已一致的精确小写名称与空集合，没有覆盖大小写、空格、连字符、τ/tau、自然语言消融名改写与无匹配 fail-closed。

## 4. 综合分析

### 4.1 从现象到根因

C-19 失败链可分解为三段：

1. **上游命名漂移（生成阶段）**：Stage 09 `exp_plan.yaml` 输出自然语言/大小写混合条件名（`CUSUM`、`EWMA`、`tau-KL coarse screening`、`remove tau-KL coarse screening`、`use Euclidean embedding instead of Frechet`）；Stage 10 蓝图生成在提示词示例和代码可读性驱动下，把条件名映射为 snake_case 条件 ID（`tau_kl_coarse_screening`、`remove_tau_kl_coarse_screening`、`remove_frechet_adjoint_state_detector`、`euclidean_embedding_instead_of_frechet`、`cusum`、`ewma`），且没有显式保存 plan 原始名 ↔ 条件 ID 的映射。
2. **对账侧精确匹配（门禁阶段）**：`identifiability.plan_conditions` 抽取 plan 原始字符串；`identifiability_issues` 对 `controls.positive/negative` 与 `baselines` 的 `condition_ref` 做 `ref not in conditions` 精确成员判断；4 个引用全部因为大小写/空格/连字符差异被判为不在计划条件中。`_code_generation.py` 随后以 `identifiability` gate fail 返回 `exit_class=unidentifiable`。
3. **下游未失败但被误判（运行证据）**：生成代码 `main.py` 的 `REGISTRY` 与 `results.json` 6 个条件全部一致并执行；`integration_probe` 通过、`entrypoint/evidence/alignment/metric_scan/smoke` 全 pass。说明本次失败不是“计划中的条件未被实现/运行”，而是跨阶段条件身份对账契约缺失导致的硬失败。

**根因判定**：C-19 的直接根因是 **Stage 09 plan 条件名称与 Stage 10 蓝图/代码条件标识符之间没有 canonical key 或显式别名映射，而 `identifiability` 门禁以原始字符串做精确成员校验**；放大器是 **提示词只口头要求“appears in plan”但 schema 示例/命名示例鼓励 snake_case 且未强制映射落盘**。不是 P-396 S-1/S-2/S-3 回归，也不是实验条件缺失或 probe 问题。

### 4.2 备选方案对比（供后续设计裁决，不在本批落设计）

| 方案 | 覆盖度 | 代价 / 风险 | 当前判定 |
|---|---|---|---|
| **保持现状精确匹配 + 只改提示词** | 不改代码 | 提示词无约束力（S-8/S-11）；模型仍可因大小写/连字符/消融改写再次失败；无回归测试保护 | **不足**；拒绝作为唯一方案 |
| **在 `identifiability` 门禁做纯 slug 归一化**（casefold、空白/连字符、τ/tau 等映射为 `_`） | 能覆盖当前 4 条引用（controls/baselines）及常见大小写/分隔符差异 | 不能覆盖 `use Euclidean ... instead of Frechet` vs `euclidean_embedding_instead_of_frechet` 等语义压缩型消融名；若在不匹配时继续判不过，仍可能误杀合法运行 | **必要但不充分**；适合作为候选单元之一 |
| **只在蓝图生成侧强制 `condition_ref` 逐字复制 plan 名称** | 可避免当前漂移 | 条件名含空格/连字符/大小写时，`REGISTRY` dict key 与 Python 标识符/代码生成仍可能二次归一化；且蓝图 `conditions`/代码/识别块需全链路一致，单点约束易失配 | **不足**；必须与代码/结果侧一并设计 |
| **显式 plan 原始名 ↔ 条件 ID 映射（蓝图字段/alias）+ 规范化成员校验** | 覆盖当前与消融语义压缩类（显式映射可声明 `use Euclidean...` ↔ `euclidean_embedding_instead_of_frechet`）；保留 fail-closed：无映射且归一化不匹配仍报错 | 需要定义蓝图字段/兼容旧蓝图（无映射字段时退化为归一化/精确匹配）；需同步提示词与测试 | **优先候选方向**（后续设计细化） |
| **模糊语义匹配 / 嵌入相似度把 `CUSUM` 与任意近似条件视为同一** | 表面上提高通过率 | 语义相似≠同一实验条件；可能把未实现条件误判为已实现，破坏可识别性门禁的审计价值；且引入新依赖/不确定性 | **拒绝** |
| **删除/放宽 identifiability 对 controls/baselines 的 plan 成员检查** | 立即通过 | 削弱 B-42 可识别性契约，可能放过真正缺失的对照/基线条件 | **拒绝** |

### 4.3 对后续设计的输入（非最终决策）

- 必须区分两层：
  1. **确定性字符归一化**（大小写、空白、`-`/`_`、τ/`tau`/`T` 等符号差异），服务于无显式映射时的常见命名漂移；
  2. **显式条件别名/plan_ref 映射**，服务于 `use X instead of Y` ↔ `X_instead_of_Y` 等不能靠字符归一化可靠还原的语义压缩型条件名。
- 归一化后仍无匹配时必须保留 fail-closed（`identifiability_*_not_in_plan` 继续触发），不得用模糊匹配或“近似通过”掩盖真实未实现条件。
- 需要评估统一条件提取/身份来源：`identifiability.plan_conditions` 与 `stage10_alignment._plan_conditions` 并存且语义不同，后续设计应明确单一真值或明确各自用途，避免只修一处。
- 任何候选变更都需要独立回退开关（命名规范机制更新）、既有 P-367 语料/测试零回归与新增真实形态红→绿测试。

## 5. 幻觉抑制审查

### 5.1 内部 E1 证据核验表

| 声明 / 事实 | 证据 |
|---|---|
| `p396-onsite-stage10` 3286.6 s、`exit_class=unidentifiable`、唯一失败门禁 identifiability | C 站 `stage-10/stage_verdict.json`、`p396-stage10.log`；`identifiability_report.json` `status=fail`, `issue_count=4` |
| `probe`/`entrypoint`/`evidence`/`alignment`/`metric_scan`/`smoke` 均 pass，probe `ok=true` | C 站 `stage-10/stage_verdict.json`、`integration_probe.json`、`stage-10/p396-stage10.log` |
| `exp_plan.yaml` 原始条件名与蓝图/代码 snake_case 条件名不一致 | C 站 `stage-09/exp_plan.yaml`、`stage-10/architecture_spec.yaml`、`stage-10/experiment/main.py`；本地只读重放输出（§3.1.5） |
| `results.json` 6 个条件均实际执行 | C 站 `stage-10/experiment/results.json` 的 `conditions` 键与每个条件的 `seed_0/1/2`、`mean`、`std` |
| 4 条 issue 分别为 controls positive/negative 与 baselines cusum/ewma | C 站 `stage-10/identifiability_report.json` 逐条 `subject` 与 `detail`；本地重放一致 |
| `identifiability.plan_conditions` 读取 baselines/proposed_methods/ablations 原始字符串，不做归一化 | 本仓 [identifiability.py L337-L386](../../researchclaw/pipeline/identifiability.py#L337-L386) |
| `identifiability_issues` 用 `ref not in conditions` 精确判定并产出两类 not_in_plan | 本仓 [identifiability.py L896-L911](../../researchclaw/pipeline/identifiability.py#L896-L911) |
| 提示词要求 condition_ref 出现在 plan，但示例为 snake_case 占位且命名要求鼓励 snake_case | 本仓 [shared.py L973-L993/L1152-L1161](../../researchclaw/prompts/shared.py#L973-L993)、[ml.py L372-L390](../../researchclaw/prompts/ml.py#L372-L390)、[_experiment_design.py L265-L267](../../researchclaw/pipeline/stage_impls/_experiment_design.py#L265-L267) |
| P-396 三单元本轮未触发、非回归 | C 站 `stage-10/codegen_diag.json`（`exec_fix.ran=true, ok=true`, 无 `review_rollback`）、`late_rewrite_guard.json`（无 `config_contract_regression`）、部署自检三开关 True；`config.py` 类名 `Config`、`data.py` 使用 `config.seed` |

### 5.2 技术声明核验

| 声明 | 证据 |
|---|---|
| C-19 失败与实验条件缺失无关 | `results.json` 6 条件齐全；`main.py` `REGISTRY` 6 条件；probe 通过；identifiability 仅报条件名不在 plan |
| 单纯 slug 归一化可解决当前 4 条引用 | 本地重放：4 个引用归一化后均匹配蓝图条件；但消融名 `use Euclidean ...` 归一化后仍不与 `euclidean_embedding_instead_of_frechet` 相等，故只能解决当前引用，不能覆盖所有条件映射 |
| 不是 P-396 S-1/S-2/S-3 回归 | 三开关部署自检 True；`Config` 旧类名、probe 通过；`late_rewrite_guard.json` 无 S-2 契约拒绝记录；`codegen_diag.json` 无 `review_rollback` 且 `exec_fix.ok=true` |
| 外部锚点仅复用 P-394 已核验来源 | 本批未新增 WebSearch/WebFetch；§3.2 三条链接与事实来自 P-394 RESEARCH §3.2/§5.1 |
| 本批无代码/门禁改动 | 仅新增 RESEARCH.md、P-397 PROGRESS 行、P-397 session 与 P-396 C-19 登记；未修改 `researchclaw/`/`tests/`/门禁脚本 |

### 5.3 局限与待修正项

- 当前只观察到一次 C-19 现场条件命名漂移；不能据此宣称所有模型/主题都会产生完全相同的命名差异。后续设计应基于“可重复的命名归一化/显式映射”而非特判本次 6 个字符串。
- `use Euclidean embedding instead of Frechet` 与 `euclidean_embedding_instead_of_frechet` 的映射只在本地重放中人工对照发现；当前 `identifiability` 门禁只检查 controls/baselines，未检查该 ablation 引用，因此它未出现在 4 条 issue 中；后续设计需评估是否覆盖全部 `identifiability`/蓝图条件引用。
- C-19 复验的 `p396-onsite-stage10` 复制了历史 `run_mandate.json`（`g7-baseline-p346` 已知告警），不影响 Stage 10 identifiability 判定与结论。
- 本调研保持根因结论不变；后续同 feature 已落 [DESIGN.md](./DESIGN.md) v1.0，U-1..U-4 的裁决、接口签名、回退常量与红→绿测试见 DESIGN §3/§6/§8；本调研未改生产代码/测试/门禁。

## 6. 对后续设计的输入与未决项（已由 [DESIGN.md](./DESIGN.md) §8 裁决）

### 6.1 候选边界（供后续 DESIGN 细化）

- **B-1 命名归一化**：定义确定性的条件键归一化规则（大小写、空白、`-`/`_`、τ/tau 等符号），并评估是否由一个共享 helper 同时服务 `identifiability.plan_conditions` 与相关对账入口；归一化规则必须可测试、可回退，且不改变无匹配时的 fail-closed。
- **B-2 显式条件映射**：评估在蓝图 `conditions` 条目或 `identifiability` 块中承载 plan 原始条件名/规范 ID 的映射（字段名与兼容旧蓝图策略待设计），使 `use Euclidean embedding instead of Frechet` 这类语义压缩条件可被确定性对齐，而不是靠模糊匹配。
- **B-3 真值源收敛**：处理 `identifiability.plan_conditions` 与 `stage10_alignment._plan_conditions` 的双实现差异，明确测试与调用边界，避免未来出现一侧放行/一侧判红的漂移。
- **B-4 提示词与示例一致性**：后续设计评估如何使蓝图提示词示例与“condition_ref 必须与 plan 一致”的要求不互相冲突（例如示例强调复制 plan 名称或要求显式映射字段），但不以提示词作为唯一保证。

### 6.2 未决项（U-1..U-4）

| 编号 | 未决问题 | 后续设计需裁决 |
|---|---|---|
| U-1 | 归一化字符集范围（ASCII slug / Unicode NFKC / τ→tau / 大小写 / 连续分隔符折叠）与是否引入 `unicodedata` | 规则必须确定性、可测试、零新依赖；是否仅 ASCII 即可覆盖当前仓/现场案例 |
| U-2 | 语义压缩型消融条件（如 `use X instead of Y` vs `X_instead_of_Y`）如何对齐 | 显式映射字段优先；拒绝无约束模糊匹配；需定义无映射时不匹配的报错语义 |
| U-3 | 映射的落盘位置与兼容策略（蓝图 `conditions` 条目字段 / `identifiability` 子字段 / plan 侧） | 需兼容旧蓝图无映射时退化为归一化或精确匹配；不得破坏现有蓝图层级 schema/P-367 语料 |
| U-4 | 两份条件提取函数（`identifiability.plan_conditions` 与 `stage10_alignment._plan_conditions`）是统一还是保留各用途并明确文档/测试 | 避免双真值源；需评估对既有 alignment 测试/P-381/P-382/P-383 的影响与回退开关 |

## 7. 结论

C-19 现场失败链的根因不是 P-396 回归，也不是实验条件缺失，而是 **Stage 09 plan 自然语言条件名 ↔ Stage 10 蓝图/代码 snake_case 条件 ID 之间缺少 canonical key 或显式别名映射，而 `identifiability` 门禁采用原始字符串精确成员判断**；提示词示例与命名要求鼓励 snake_case 却未强制映射落盘，是放大器；既有 P-367 测试只覆盖精确小写名称，未覆盖真实命名漂移。后续同 feature 已落 [DESIGN.md](./DESIGN.md) v1.0：S-1 确定性归一化（B-1）、S-2 显式 `plan_ref` 映射与提示词契约（B-2/B-4），D-3 保留 alignment 双提取边界（U-4 裁决），并提供红→绿测试清单；本调研与设计均未改生产代码/测试/门禁，后续 T1 实施待批准。
