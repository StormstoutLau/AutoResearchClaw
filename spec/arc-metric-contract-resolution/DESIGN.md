---
id: arc-metric-contract-resolution-DESIGN
type: design
version: 1.5
status: verified
date: 2026-12-13
depends: []
upstream: null
---

# 设计：Stage 12 指标契约解析贯通（P-348）

> **上游事实来源**：[arc-b-site-stage12-metric-contract-20261212.md](../../docs/arc-b-site-stage12-metric-contract-20261212.md)（B 站现场取证，已过独立审查 18 PASS / 0 FAIL）。
> **批次档位**：T1（运行时契约变更）。本文件为 Step 3 产出；`RESEARCH.md` 与 `IMPLEMENTATION.md` 按 T1 要求于提交前补齐。
> **本版只交付设计**，不含实现、不改运行时语义。

## 1. 设计目标

在**不改 Stage 10 生成链、不改 `validate_metrics` 判定阈值、不新增第三方依赖**的前提下，把 Stage 12 的主指标解析从「读配置字面量」推进为「复用 Stage 10 已解析结果 + 形态归一 + 层级区分」：

| 单元 | 目标 | 对应缺陷 |
|---|---|---|
| U-1 契约解析接线 | Stage 12 复用 `stage-10/metric_source.json` 的已解析 metric；config 仅在非占位符时兜底 | D1 / D2 / D3 |
| U-2 名称归一 | 蓝图全名（`Change-point detection F1 score`）可命中结果短名（`f1` / `…/f1`）；多命中显式报歧义 | D4 |
| U-3 层级区分与聚合 | 顶层退化键（`f1=0.0`）不与条件路径键（`…/f1=0.0909`）混收 | D5 |
| U-4 方向解析与占位符拦截 | 方向按蓝图/计划/期望推导，兜底留痕；占位符在 Stage 12 显式失败，Stage 09 缺声明仅 WARN 落账（Q1 裁决） | D6 |

**非目标**：改 Stage 10 代码生成与修复链；改 baseline/canary/zero-metric 的判定语义；跨 run 记忆；指标数值的科学合理性评价；引入向量库或新依赖。

## 2. 设计依据

### 2.1 取证结论 → 决策

| 取证事实 | 设计决策 | 引用 |
|---|---|---|
| Stage 12 的 `metric_key` 唯一来源是 `config.experiment.metric_key`，默认字面量 `primary_metric` | D-348-1：建立显式优先级链，config 降为最后一档 | 取证 §4.1、[_execution.py L1002-L1014](../../researchclaw/pipeline/stage_impls/_execution.py#L1002-L1014) |
| Stage 10 已有 `resolve_metric` 与 `metric_source.json`，但零读者 | D-348-2：`metric_source.json` 升为契约真值源第一档，不新造解析器 | 取证 §4.3、[codegen_evidence.py L1332-L1350](../../researchclaw/pipeline/codegen_evidence.py#L1332-L1350) |
| `is_placeholder_metric` 已存在，但 Stage 12 不调用 | D-348-3：占位符在 Stage 12 显式失败，不再伪装成 `metric_missing` | [metric_contract.py L61-L63](../../researchclaw/pipeline/metric_contract.py#L61-L63)（v1.3 起由 `codegen_evidence` 下沉至此） |
| 蓝图声明全名，结果键为短名 | D-348-4：候选集展开 + 唯一命中，禁止模糊前缀 | 取证 §6 项 4 |
| 145 个值中大量 `0.0`，顶层 `f1` 与条件路径键混收 | D-348-5：层级优先 `path`，顶层零值单独判退化 | 取证 §2.3 |
| `metric_direction` 默认 `minimize`，本 run baseline=null 使缺陷不可见 | D-348-6：方向同优先级解析，兜底必须留痕 | 取证 §4.2 |
| `exp_plan` 的 `metrics:` 为字符串列表，无 primary 标记；且 experiment_design 的提示词模板未要求模型声明 `primary_metric`（Q1 裁决依据；核验：prompts 目录内 `primary_metric` 仅 3 处，全在 Stage 10 代码生成 prompt 的 CEILING/FLOOR 语境，指生成代码里的指标变量名，与 exp_plan 声明无关） | D-348-7：Stage 09 出口 WARN + 落账；占位符拦截收敛到 Stage 12 | 取证 §4.3 路径 1/2、prompt 模板缺口 |
| **溯源**：Stage 10 早已实现「plan 优先于 config」（`_plan_metric`，B-38 M2-A，docstring 明言「config 唯一来源是缺陷」） | D-348-9：`_plan_metric` 提升为公共函数供 Stage 10/12 共用，**不重写第二套 plan 解析**（Step 4 发现 2） | [_code_generation.py L157-L191](../../researchclaw/pipeline/stage_impls/_code_generation.py#L157-L191) |

### 2.2 ADR-0010 三问

1. **放哪层？** Layer-1 契约层：解析与归一函数置于 `pipeline/metric_contract.py`，接线点仅在 Stage 12 出口一处、Stage 09 出口一处；不新增服务、不改门禁裁决逻辑。
2. **激活条件？** 始终激活（属缺陷修复，不设开关）；但所有新行为在「无法解析」时**显式失败**而非静默放行。
3. **未激活副作用 = 0？** 不适用（无开关）。就绪性由既有调用方保证：`resolve_contract_metric` 在 `metric_source.json`/`exp_plan` 均缺失时回退 config，与现状等价——除占位符被拒（D-348-3）外，行为对老 run 保持兼容。

## 3. 职责边界（ADR-0002）

- **职责内**：主指标名的解析优先级；全名到结果键的形态归一；值所属层级的选择；方向的解析来源；占位符与缺失声明的显式失败；上述决策的落盘可审计。
- **职责外**：实验结果是否科学有效；指标数值是否达标；`validate_metrics` 的既有阈值（baseline 比较、canary 证明、zero 合法性）；Stage 10 的代码生成质量；跨 run 记忆。

## 4. 架构设计

### 4.1 模块划分

| 模块 | 职责 | 变更类型 |
|---|---|---|
| `pipeline/metric_contract.py` | 新增 `MetricResolution`、`resolve_contract_metric`、`candidate_keys`、`select_layer`、`resolve_contract_direction`；另新增带层级标记的 `metric_values_tagged`（`metric_values` 签名**逐字不动**，见 §9.1） | 扩展（不破坏既有签名） |
| `pipeline/codegen_evidence.py` | 指标名原语 `normalize_metric` / `is_placeholder_metric` / `PLACEHOLDER_METRIC` **下沉至 `metric_contract`**，自身改为模块级引入（符号仍可从本模块取到）；`resolve_metric` 等 Stage 10 专属逻辑不动 | 符号迁出（3 个），无行为变更 |
| `pipeline/_helpers.py` | `StageResult` 无 `warnings` 字段（`_helpers.py:36-48`）→ 通道不可用（Step 4 发现 1） | 只读 |
| `pipeline/stage_impls/_execution.py` | Stage 12 出口改用 `resolve_contract_metric` + `select_layer`；`metric_contract.json` 增审计字段 | 单点替换 |
| `pipeline/stage_impls/_code_generation.py` | **`_plan_metric` 提升为公共函数** `plan_metric()`（Step 4 发现 2：第二档必须复用它，否则 p346 的复数 `metrics:` 会落空） | 函数迁移 + 2 处调用改名 |
| `pipeline/stage_impls/_experiment_design.py` | Stage 09 出口新增主指标声明 WARN 记录（**独立文件** `stage-09/metric_declaration.json`，不失败） | 单点新增 |

### 4.2 数据流

```
stage-09/exp_plan.yaml ──(plan_metric 解析)──────┐
stage-10/metric_source.json ──(metric,source)──┼─→ resolve_contract_metric
stage-11/metric_expectation.json ──(metric)────┤        │
config.experiment.metric_key ─(非占位符才采纳)──┘        ↓
                                              (key, source, candidates)
                                                        ↓
results.metrics ──→ metric_values_tagged(candidates) ──→ select_layer(path>mean>top)
                                                        ↓
                                          validate_metrics(既有阈值不变)
                                                        ↓
                                   stage-12/metric_contract.json（含审计字段）
```

### 4.3 写入/读取点清单

| 点 | 位置 | 写入/读取 | 说明 |
|---|---|---|---|
| R1 | `stage-10/metric_source.json` | 读 | 第一档真值源（Stage 10 已解析结果） |
| R2 | `stage-09/exp_plan.yaml` | 读 | 第二档：`plan_metric()` 解析（复数 `metrics` 取首个非占位符项） |
| R3 | `stage-11/metric_expectation.json` | 读 | 第三档：`metric` 字段 |
| R4 | `config.experiment.metric_key` | 读 | 第四档；`is_placeholder_metric` 为真则视为缺失 |
| R5 | `stage-12/runs/*.json` 的 `metrics` | 读 | 被匹配的结果面 |
| W1 | `stage-12/metric_contract.json` | 写 | 增 `resolved_key` / `resolved_source` / `layer` / `matched_candidate` / `placeholder_seen` |
| W2 | `stage-09/metric_declaration.json` | 写 | 缺声明时落 `metric_declaration_missing: warn`（**独立文件**；不写 `stage_health.json`——executor 独占覆写，见 Step 4 发现 1） |
| W3 | `stage-12/metric_declaration.json` | 写 | 方向四档全缺失时落 config 兜底（§5.4；由 `resolve_contract_direction` 在 Stage 12 出口写出，v1.4 补登记） |

## 5. 接口定义

### 5.1 U-1 契约解析接线

```python
@dataclass(frozen=True)
class MetricResolution:
    key: str                 # 解析出的指标名（可能是全名或短名）
    source: str              # metric_source | exp_plan | expectation | config | missing
    placeholder_seen: bool   # 链上是否见过占位符
    candidates: tuple[str, ...]  # 归一候选（含 key 本身）

def resolve_contract_metric(run_dir: str | Path, config: Any) -> MetricResolution: ...
```

优先级（逐档尝试，命中即返回；每档都要求非空且非占位符）：

1. `stage-10/metric_source.json` 的 `metric`
2. `stage-09/exp_plan.yaml` 经**公共函数 `plan_metric()`** 解析（= 提升后的 `_plan_metric`：取 `metrics` 列表首个非占位符项，支持 dict 的 `name`/`metric`/`key`；**不是**只认 `primary_metric` 键——p346 的 plan 只有复数列表）
3. `stage-11/metric_expectation.json` 的 `metric`
4. `config.experiment.metric_key`

四档全失败 → `source="missing"`、`key=""`，由调用方判 `metric_declaration_missing`。

### 5.2 U-2 名称归一

```python
def candidate_keys(name: str) -> tuple[str, ...]: ...
def metric_values_tagged(
    metrics: Mapping[str, Any], candidates: Sequence[str],
) -> list[tuple[str, str, float]]: ...   # (matched_key, layer, value)
```

归一规则（对 `Change-point detection F1 score`）：
去尾部 `score|metric|value` → 取最后语义段（`F1`）→ 去非字母数字 → 小写，得 `f1`；同时保留 `snake_case` 形态 `change_point_detection_f1_score`。候选集至少含：`<key>`、`<last_segment>`、`<snake_case_full>`。

匹配与歧义：

- 每个候选按既有三种形态匹配（精确、`<prefix>/<candidate>`、`<candidate>_mean`）。
- **唯一性约束**：若多个不同候选各自命中且归一化后不同（如 `f1` 与 `f1_macro`），报 `metric_ambiguous` 并列出候选；**禁止取第一个**。

### 5.3 U-3 层级区分与聚合

`layer` 取值：`path`（`…/<key>`）、`mean`（`<key>_mean`）、`top`（精确 `<key>`）。

选择规则（确定性，按序短路）：

1. `path` 非空 → 只用 `path`
2. 否则 `mean` 非空 → 只用 `mean`
3. 否则 `top` 非空 → 用 `top`；若 `top` 全为 `0.0` 且结果中存在 `n_predictions` → 附加失败 `metric_top_level_degenerate`

### 5.4 U-4 方向解析与占位符拦截

```python
def resolve_contract_direction(run_dir: str | Path, config: Any) -> tuple[str, str]: ...
```

来源顺序：蓝图 `higher_is_better`（经 `metric_source.json` 存在性判定）→ `exp_plan.direction` → `expectation.direction` → `config.experiment.metric_direction`（**兜底时 `logger.warning` 并写 `stage-12/metric_declaration.json`**——同 D-1，不写 `stage_health.json`）。

Stage 09 出口（**Q1 裁决 = 方案②**）：`exp_plan` 无法给出可用主指标且无蓝图声明时，**不失败**——记 `logger.warning` 并把 `metric_declaration_missing: warn` 写入**独立文件** `stage-09/metric_declaration.json`（**不写 `stage_health.json`**：该文件由 executor 在 stage 结束时整体覆写，stage 层写入必丢，见 Step 4 发现 1）；占位符拦截只在 Stage 12（EH-7）执行。理由：experiment_design 的提示词模板未要求模型声明 `primary_metric`，fail-fast 会把所有未来 run 卡死在 Stage 09；主链路的正确名由 Stage 10 蓝图声明提供（p346 实证 `blueprint_metric` 可用，`metric_source.json.source=blueprint`）。

## 6. 决策与替代方案

| ID | 决策 | 替代方案与不选理由 |
|---|---|---|
| D-348-1 | 四档优先级链，config 最后且占位符不采纳；第二档复用 `plan_metric()` | ①只改 config 取值（现状探路）→ 不可持续；②只在 Stage 12 读蓝图 → 与 Stage 10 已解析结果重复计算，易漂移；③**第二档自写 YAML 解析** → 与 `_plan_metric` 双实现漂移（Step 4 发现 2） |
| D-348-2 | `metric_source.json` 升为第一档真值源 | 直接调用 `resolve_metric(stage-10)` → 每次需重载 blueprint，成本高且绕过已落盘的 source 审计字段 |
| D-348-3 | 占位符显式失败（`metric_placeholder`） | 沿用 `metric_missing` → 失败信息误导取证方向（本次取证即被误导） |
| D-348-4 | 候选集 + 唯一命中；歧义即失败 | 模糊前缀/子串匹配 → 误配风险高且不可审计 |
| D-348-5 | `path > mean > top` 层级短路 | 合并全部值 → `0.0` 污染，后续阶段基于错误主指标 |
| D-348-6 | 方向四档解析，兜底留痕 | 保持 `minimize` 默认 → 方向性错误静默 |
| D-348-7 | Stage 09 出口 WARN + 落账；占位符拦截收敛到 Stage 12（**用户裁决 Q1=②，2026-12-13**） | ① fail-fast 且不扩 prompt → 未来 run 全部卡死 Stage 09；② 同批扩 Stage 09 prompt → 触模型行为，与「不改 Stage 10 生成链」边界冲突；③ 仅 Stage 12 兜底 → 缺陷延后暴露的代价由 `metric_placeholder` 明确文案 + blueprint 档兜底补偿 |
| D-348-9 | `_plan_metric` 提升为公共 `plan_metric()`，Stage 10/12 共用（Step 4 发现 2） | ① Stage 12 复制一份解析 → 双实现漂移，违反单点真值源；② 保持私有 + import 私有函数 → 跨模块依赖私有符号，Stage 10 重构即断链 |

## 7. 不变式

- **I-1 不静默**：四档全失败、命中歧义、顶层退化三种情况都必须产生显式失败码，不得通过。
- **I-2 唯一命中**：归一候选的命中必须唯一；不同候选结果不同即 `metric_ambiguous`。
- **I-3 确定性**：同一输入（结果 + 计划 + 配置）在任意次运行中选出同一 `key` 与同一 `layer`。
- **I-4 阈值不变**：`validate_metrics` 的 baseline/canary/zero/`n_eval` 判定逻辑与阈值逐字保留。
- **I-5 单向依赖**：依赖只有 `codegen_evidence → metric_contract` 一个方向。指标名原语与契约校验同处 `metric_contract`，**`metric_contract` 不 import `codegen_evidence`**，因此链路中不需要任何函数体内延迟 import。
- **I-6 可审计**：`stage-12/metric_contract.json` 必须能还原「选了哪个 key、来自哪档、命中哪个候选、取哪一层」。

## 8. 错误处理

| ID | 触发 | 行为 |
|---|---|---|
| EH-1 | `metric_source.json` 缺失/损坏（JSON 坏） | 记 `warning`，回退下一档；不中断 |
| EH-2 | 归一多候选命中且值不同 | 失败 `metric_ambiguous`，`detail` 列出候选与各自取值集合（v1.5 按 ADD 审计 P3-4 与实现措辞对齐） |
| EH-3 | `exp_plan.yaml` YAML 解析失败 | 视为「未声明」，回退下一档；记 `warning` |
| EH-4 | `path` 层取值含非有限浮点（NaN/Inf） | 失败 `metric_non_finite`（沿用既有码）；**非数值类型**（字符串/布尔）不参与该层，视为该层未声明，按 §5.3 退到下一层或报 `metric_missing`（v1.4 按 ADD 审计澄清） |
| EH-5 | 仅 `top` 层且全为 `0.0`，同时存在 `n_predictions` | 失败 `metric_top_level_degenerate` |
| EH-6 | 四档全失败（Stage 12）**且链上未出现占位符** | 失败 `metric_declaration_missing`，`detail` 注明 `config` 值；链上出现占位符（最终只能取到占位符）归 EH-7。Stage 09 缺声明**不产生**此码（Q1 裁决，仅 WARN）（v1.4 按 ADD 审计澄清 EH-6/EH-7 触发面） |
| EH-7 | 占位符最终成为 `key` | 失败 `metric_placeholder`，**不进入** `validate_metrics` |

## 9. 对实施的输入

### 9.1 工程约束

- 零新增第三方依赖（仅 stdlib + 既有 `yaml`）。
- 新函数均为纯函数或只读文件，便于单测；除 W1/W2/W3 外无写盘。
- `metric_values` 签名**逐字不动**；候选匹配与层级标注走新函数 `metric_values_tagged`，既有三处调用点语义不变。
- 测试基线：`tests/test_metric_contract.py` 全绿不得回退（P-247 / P-256 / P-270）。

### 9.2 风险与缓解

| 风险 | 缓解 |
|---|---|
| 归一误配（`f1` 撞 `f1_macro`） | I-2 唯一命中 + EH-2 显式歧义 |
| 新失败码破坏既有断言 | 保留旧码语义，新码仅在对应场景新增；同步补测试 |
| 老 run 无 `metric_source.json` | 四档链天然回退，行为等价现状（除占位符） |
| 方向修复在有 baseline 的 run 才显效 | 验收补一条带 baseline 的方向用例 |
| Stage 09 缺声明长期无人修 | WARN 每次落 `stage-09/metric_declaration.json` 可计数观测；后续批次若扩 prompt，本 WARN 自动转沉默 |

## 10. Review（Step 4 独立 pass，已执行 2026-12-13）

### 10.1 机械复核结果

| 核验项 | 方法 | 结果 |
|---|---|---|
| 锚点行号有效性 | 逐条比对 `_execution.py L1002-L1014`、`metric_contract.py L61-L63`、`codegen_evidence.py L1332-L1350`、`_code_generation.py L157-L191` | 4/4 命中所指代码（v1.3 已随符号下沉刷新） |
| prompt 模板断言（Q1 裁决依据） | grep `researchclaw/prompts` 全文 `primary_metric` | 仅 3 处，全在 Stage 10 代码生成 prompt 的 CEILING/FLOOR 语境 → 断言成立，并澄清其与 exp_plan 声明无关 |
| 接口可实现性 | 逐个核对被依赖符号的现状 | 发现 1（见 D-1）、2（见 D-2） |
| 错误码互斥性 | EH-1..EH-8 触发条件两两比对 | 无重叠；EH-6（Stage 12） 与 EH-8（Stage 09 WARN）作用域已分离 |
| 不变式可测性 | I-1..I-6 → CHECKLIST 验收项映射 | 6/6 有对应验收项 |
| DESIGN ↔ CHECKLIST 对齐 | §5→API-1..6、§8→EH-1..8、§7→I-1..6、单元→A-1..4 | 全对齐；接口新增第二档语义后需同步 CHECKLIST API-1 |
| 编号连续性 | D-348-1..9 / U-1..4 / A-1..4 / API-1..6 / EH-1..8 / I-1..6 | 无跳号、无重号（D-348-8 缺号：原计划用 8 记录「不设开关」，因 Q2 未单独裁决，改为在 §2.2 ADR-0010 第 2 问留痕，不占号） |

### 10.2 发现与处置

| ID | 级别 | 发现 | 证据 | 处置 |
|---|---|---|---|---|
| D-1 | **P1** | W2 设计不可实现：`stage_health.json` 由 executor 在 stage 结束**整体覆写**（固定 7 字段、无 warnings），stage 实现层的写入必被冲掉；`StageResult` 亦无 `warnings` 字段 | `executor.py:892-904`、`_helpers.py:36-48` | W2 改为**独立文件** `stage-09/metric_declaration.json`；§4.1 增 `_helpers.py` 只读条目；§5.4 同步 |
| D-2 | **P2** | 第二档语义错误：DESIGN 原写「exp_plan 的 `primary_metric`」，而 p346 的 plan 只有复数 `metrics:` 列表 → 该档在真实数据上会落空；且 Stage 10 早已实现 plan 优先（`_plan_metric`，B-38 M2-A） | `_code_generation.py:157-191` | 第二档改为复用**公共 `plan_metric()`**（由 `_plan_metric` 提升）；新增 D-348-9；§2.1 增溯源行；§4.1 改 `_code_generation.py` 变更类型；§4.2/§4.3 同步 |
| D-3 | P3 | prompt 断言缺限定，易与 Stage 10 代码模板的 `primary_metric` 变量混淆 | prompts 目录 grep | §2.1 补限定语 |

**结论**：P1/P2 已在本版（v1.2）修订并复核通过；无未决 P1/P2。DESIGN 升 `status: verified`，可进入 IMPLEMENTATION。

### 10.3 遗留（交由 IMPLEMENTATION / 后续批次）

1. `metric_contract.json` 增审计字段需确认写入方（stage 实现 vs `_validate_metrics`）——在 IMPLEMENTATION 中定位落点。
2. `plan_metric()` 公共化的落点已定为 `metric_contract.py`（与指标名原语同层），依赖为 `_code_generation → metric_contract` 单向（v1.3）。
3. Stage 09 提示词扩写（让模型显式声明 `primary_metric`）**不在本批**，登记为后续候选——本批以 WARN 观测替代。

### 10.4 v1.3 修订（2026-12-13，用户裁决：消除延迟 import）

| 项 | v1.2 | v1.3 |
|---|---|---|
| 指标名原语归属 | `codegen_evidence`（`metric_contract` 需反向读取） | `metric_contract`（更底层）；`codegen_evidence` 模块级引入 |
| 依赖形态 | `codegen_evidence → metric_contract` 与反向读取并存 → 必须用函数体内延迟 import 规避环 | **单向** `codegen_evidence → metric_contract`，**零延迟 import** |
| `plan_metric()` 落点 | 待定（`codegen_evidence` 或新模块） | `metric_contract.py` |
| 调用方影响 | — | 无：4 个调用方仍从 `codegen_evidence` 取符号（该模块经模块级 import 持有同名属性） |

> 代码侧已在本次修订中落地（`metric_contract.py` 新增 `PLACEHOLDER_METRIC` / `normalize_metric` / `is_placeholder_metric`，`codegen_evidence.py` 删除同名定义并改为引入）；验收读数见 IMPLEMENTATION §11。

### 10.5 v1.4 修订（2026-12-13，ADD 审计 Tier 2 修复）

来源：[arc-p348-metric-contract-audit-20261213.md](../../docs/arc-p348-metric-contract-audit-20261213.md)（ADD 审计：0 P0 / 1 P1 / 7 P2 / 4 P3）。本次只做**文档澄清与写盘点补登**，不改变任何决策与不变式：

| 项 | v1.3 | v1.4 | 审计项 |
|---|---|---|---|
| 写盘点清单 | 只有 W1/W2 | 增 **W3** `stage-12/metric_declaration.json`（§5.4 早已要求，§4.3 漏登） | P2-2 |
| §9.1 写盘约束 | 「除 W1/W2 外无写盘」 | 「除 W1/W2/**W3** 外无写盘」 | P2-2 |
| EH-4 | 「`path` 层存在但全为非数值 → `metric_non_finite`」 | 明确**非有限浮点**走 `metric_non_finite`；**非数值类型**视为该层未声明（退层或 `metric_missing`） | P2-1 |
| EH-6 | 「四档全失败 → `metric_declaration_missing`」 | 增「**且链上未出现占位符**」；占位符归 EH-7（与 CHECKLIST 场景 D 一致） | P2-3 |
| §5.4 蓝图档 | 「经 `metric_source.json` 存在性判定」 | 措辞不变，代码侧补齐该判定（`_blueprint_direction` 先查 `metric_source.json`） | P2-4 |

### 10.6 v1.5 修订（2026-12-13，ADD 审计 Tier 3 修复）

同一审计报告的 Tier 3：仅措辞对齐与「复算只比对同一层」的口径登记，不改变任何决策与不变式。

| 项 | v1.4 | v1.5 | 审计项 |
|---|---|---|---|
| EH-2 `detail` | 「列出候选与各自值域」 | 「列出候选与各自**取值集合**」（与实现 `key=[sorted(values)]` 一致） | P3-4 |
| §5.4 方向兜底 source | 未定义取值 | 与 IMPLEMENTATION F-2 对齐为 `config_fallback`（代码侧同步） | P3-2 |
| P-256 复算口径 | 「两侧同一 key」 | 「两侧同一 key **且同一层**；选中层在 stdout 无值时不比对」（避免跨层比较造出假阳性） | P2-6 |
