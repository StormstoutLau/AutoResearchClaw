---
id: arc-stage10-identifiability-condition-keys-DESIGN
type: design
version: 1.0
status: draft
date: 2026-12-20
depends: [arc-stage10-identifiability-condition-keys-RESEARCH, arc-stage10-config-contract-and-probe-config-CHECKLIST]
upstream: arc-stage10-identifiability-condition-keys-RESEARCH
---

# 机制设计草案：Stage 10 可识别性门禁条件键归一化与显式 `plan_ref` 映射

> **Feature**: arc-stage10-identifiability-condition-keys（P-397 根因立项调研 + 机制设计 + 同批 T1 小范围实施；S1 缺陷型）
> **创建日期**: 2026-12-20
> **状态**: draft（Step 2 设计完成；同批 T1 实施见 [IMPLEMENTATION.md](./IMPLEMENTATION.md) / [CHECKLIST.md](./CHECKLIST.md)）
> **上游**: [RESEARCH.md](./RESEARCH.md)
> **下游**: [IMPLEMENTATION.md](./IMPLEMENTATION.md)、[CHECKLIST.md](./CHECKLIST.md)（S-1/S-2 已落地，C-20 现场复验待后续安排）

---

## 1. 设计目标与范围边界

### 1.1 问题陈述

C-19（`p396-onsite-stage10`）在 `probe` 等门禁通过后，以 `exit_class=unidentifiable` 失败于 `identifiability` 门禁 4 条 `not_in_plan`：

- Stage 09 `exp_plan.yaml` 条件名是自然语言/大小写混合：`CUSUM`、`EWMA`、`tau-KL coarse screening`、`remove tau-KL coarse screening`、`use Euclidean embedding instead of Frechet` 等；
- Stage 10 蓝图 `conditions`、`identifiability` 引用、生成 `main.py` `REGISTRY` 与 `results.json` 使用一致的 snake_case 条件 ID：`tau_kl_coarse_screening`、`remove_tau_kl_coarse_screening`、`remove_frechet_adjoint_state_detector`、`euclidean_embedding_instead_of_frechet`、`cusum`、`ewma`；
- `identifiability.plan_conditions()` 从 `baselines ∪ proposed_methods ∪ ablations` 原样返回字符串；`identifiability_issues()` 对 `controls.positive/negative` 与 `baselines` 做 `ref not in conditions` 精确成员判断，无规范化、无显式映射；
- 生成 `main.py` 与 `results.json` 显示全部 6 个条件均已实现并执行，`integration_probe` 通过；因此失败根因是条件身份对账契约缺失，不是实验条件缺失或 P-396 回归。

### 1.2 单元清单（S-1..S-2）

| 编号 | 名称 | 责任层 | 独立回退开关 | 目标 |
|---|---|---|---|---|
| **S-1** | 条件键确定性归一化 | [identifiability.py](../../researchclaw/pipeline/identifiability.py) | `IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED = True` | 定义 `canonical_condition_key()`，在 `identifiability_issues` 的 plan 条件成员解析中增加确定性归一化匹配；保持错误码/消息/空条件跳过语义，未匹配仍 fail-closed |
| **S-2** | 显式 `plan_ref` 映射与提示词契约 | [identifiability.py](../../researchclaw/pipeline/identifiability.py)、[shared.py](../../researchclaw/prompts/shared.py) | `IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED = True` | 蓝图 `conditions` 条目支持 `plan_ref`（plan 原始条件名逐字复制）；`evaluate_blueprint` 提取条件名→`plan_ref` 别名表，`identifiability_issues` 解析语义压缩型条件引用；提示词与 YAML 示例同步；无 `plan_ref` 的旧蓝图退化到 S-1/精确匹配 |

### 1.3 明确排除（非目标）

- 不修改 P-367 既有错误码（`identifiability_control_not_in_plan` / `identifiability_baseline_not_in_plan`）、`subject`、detail 文案与空 `plan_conditions` 跳过检查语义。
- 不修改 `identifiability` gate 的名称、注册顺序、`exit_class=unidentifiable` 或 `identifiability_report.json` 既有字段集合（P-367 测试对 undeclared payload 键集合有精确断言），不新增诊断字段。
- 不引入模糊语义匹配、编辑距离、嵌入相似度或“自动去掉 `use ... instead of ...`”的启发式规则；不把未映射的语义压缩条件静默放行。
- 不修改 `stage10_alignment._plan_conditions` 的现有语义（仅处理嵌套 `conditions` 键）；避免把 `baselines/proposed_methods/ablations` 注入 alignment 的 `condition_count_low` 检查而触发 `_code_conditions` 误报。该双实现边界记录为 D-3 / 非目标（U-4 裁决）。
- 不新增第三方依赖；不修改 `exit_codes.py`、`RETRYABLE_EXIT_CLASSES`、`gate_registry`、pre-commit/CI、Stage 10 生成代码/探针/P-384/P-396 机制。
- 不接受仅改提示词的方案作为唯一保证；不以删除/放宽 `identifiability` 成员检查来“修复”。

---

## 2. 设计依据

### 2.1 调研发现 → 设计决策

| 调研发现（RESEARCH §3.1） | 设计决策 | 对应单元 |
|---|---|---|
| G-1 `plan_conditions` 原样返回字符串，无规范化/映射 | 新增确定性 `canonical_condition_key` 与 resolver；`plan_conditions` 公开返回值保持原始名称列表不变，避免破坏任何既有调用方 | S-1 |
| G-2 `identifiability_issues` 精确 `ref not in conditions` | 解析顺序改为 exact → canonical key（S-1）→ `plan_ref` alias（S-2）；所有路径都要求目标确实存在于 plan 条件集合；不匹配仍产出原错误码 | S-1/S-2 |
| G-3 提示词示例鼓励 snake_case、未要求显式映射 | 蓝图提示词 §13 增加“`conditions` 每项必须带 `plan_ref`，逐字复制 plan 原始条件名（不改大小写/空格/连字符）”要求；YAML 示例展示 `name` + `plan_ref` 配对 | S-2 |
| G-4 蓝图与代码之间无 plan 原始名↔条件 ID 显式映射 | `blueprint["conditions"]` 条目承载 `plan_ref`；`evaluate_blueprint` 从蓝图构建 alias map；`identifiability_issues` 增加可选 `condition_aliases` 参数接收映射；旧蓝图无字段时退化到 S-1 | S-2 |
| G-5 两份 `plan_conditions` 实现并存且语义不同 | **U-4 裁决：保留两份语义，不在本批统一**；T1 仅改 `identifiability.plan_conditions`/`identifiability_issues` 的解析，`stage10_alignment._plan_conditions` 与 `condition_count_low` 行为保持不变；新增边界测试锁定 alignment 旧行为 | D-3（非目标） |
| G-6 P-367 测试只覆盖精确小写名称 | T1 新增红→绿测试覆盖大小写/空白/连字符/τ-tau/空条件/未匹配 fail-closed/显式 `plan_ref`/别名目标不存在/开关关闭旧行为；保留 P-367 20 例语料回归 | S-1/S-2 |
| G-7 P-396 三单元与 C-19 根因无直接关系 | 不改 P-396 S-1/S-2/S-3 代码、常量或文档结论；C-19 仅作为上游证据与回归基线 | 约束 |

### 2.2 相关 ADR 与既有约束

- **ADR-0010 三问**：
  1. **Layer**：S-1/S-2 均在 Stage 10 `identifiability` 静态对账层（纯函数）+ 蓝图提示词生成层；不新增 Layer。
  2. **激活模式**：S-1 在 `identifiability_issues` 解析 `controls`/`baselines` 的 plan 条件引用时激活；S-2 在 `evaluate_blueprint` 从蓝图 `conditions` 构建别名表并解析引用时激活；两者默认开启。
  3. **关掉后副作用**：S-1 置 `False` 时 `identifiability_issues` 仅做 exact 成员判断（恢复 C-19 前）；S-2 置 `False` 时忽略 `plan_ref`/别名表，不论蓝图是否带字段（恢复 C-19 前）；两者都 `False` 时与当前 `main` 行为逐字一致；无新增日志/diag/报告字段。两开关独立：S-1 开/S-2 关、S-1 关/S-2 开均有明确测试。
- **既有约束**：
  - 零新增第三方依赖（仅 stdlib `unicodedata`/`re`）；纯函数无 I/O，可离线测试。
  - 不触碰 `identifiability_report.json` 既有键集合（P-367 `test_report_records_codes_without_code_bodies` 断言精确键集）；不新增 gate/exit class。
  - 不触碰 3 个既有 dirty 文件与未跟踪产物；不修改 P-396/P-395/P-393 现有代码与文档结论（除上游登记外）。
  - 文档不出现 RFC1918 IP/凭证；C 站用 `<C-STATION-HOST>`。

### 2.3 外部锚点对照与边界

复用 [P-394 RESEARCH §3.2](../arc-stage10-entry-completion-repair/RESEARCH.md#32-外部案例锚点) 已核验的 3 条（不新增检索）：

| 锚点 | 已核验结论 | 本设计采用/排除 |
|---|---|---|
| S-4 SWE-agent | 确定性 linter 工具反馈，无效编辑被丢弃/重试 | 采用确定性 canonical key/alias 校验；不引入代理循环 |
| S-8 CRITIC | 外部工具验证优于无反馈自我修正 | 不把修复完全交给提示词；增加门禁侧确定性归一化与显式映射校验 |
| S-11 bug taxonomy | 语法通过≠语义/契约正确，跨阶段命名/接口假设会导致契约错误 | 将其作为跨阶段标识符契约缺陷处理；保留 fail-closed 与严格未匹配报错 |

**边界**：外部锚点仅为设计取舍旁证，非 C-19 根因证据；根因由 [RESEARCH.md](./RESEARCH.md) §3.1 内部 E1 闭合。

---

## 3. 机制设计

### 3.1 S-1 条件键确定性归一化

**文件**：[identifiability.py](../../researchclaw/pipeline/identifiability.py)

**常量**：

```python
IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED = True
```

**纯函数接口**：

```python
def canonical_condition_key(value: Any) -> str:
    """Deterministic condition-key normalization for plan/blueprint matching.

    NFKC -> strip -> casefold -> τ/Τ -> "tau" -> non-word runs -> "_" ->
    collapse/strip "_". Empty/punctuation-only input returns "".
    """
```

**规则（U-1 裁决，固定可测试）**：

1. `unicodedata.normalize("NFKC", str(value or ""))`，`strip()`；
2. 对希腊字母 tau（含大写 Τ）映射为 `"tau"`，随后 `casefold()`；
3. 用 `[\W_]+`（Unicode word 语义）把任意非字母数字/下划线连续段折叠为单个 `_`，并去掉首尾 `_`；
4. 只做上述规则；不删停用词、不做英语词干化、不做模糊相似度、不做字符编辑距离、不猜测缩写；CJK 等 `\w` 字符保留（为未来非英文条件名保留确定性）。
5. 示例（测试固化）：
   - `CUSUM` → `cusum`；`EWMA` → `ewma`
   - `tau-KL coarse screening` → `tau_kl_coarse_screening`
   - `remove tau-KL coarse screening` → `remove_tau_kl_coarse_screening`
   - `τ-KL coarse screening` → `tau_kl_coarse_screening`
   - `use Euclidean embedding instead of Frechet` → `use_euclidean_embedding_instead_of_frechet`（**不会**自动等于 `euclidean_embedding_instead_of_frechet`，该形态由 S-2 显式 `plan_ref` 处理）
   - `""` / `"---"` → `""`

**解析器与行为**：

- 新增内部 helper `_condition_ref_resolver(plan_conditions, condition_aliases=None)`，返回一个判定函数；它同时维护：
  - `raw_conditions`: 原始 plan 条件字符串集合（`str(item).strip()`；空串忽略）；
  - `normalized_conditions`: 当 S-1 开启时，对每个 raw 条件调用 `canonical_condition_key` 收集非空键；
  - `alias_map`: 仅当 S-2 开启且传入非空 `condition_aliases` 时构建（保存条件 ID → plan 原始名映射；详见 §3.2）。
- `identifiability_issues` 签名向后兼容地增加 keyword-only 参数：

  ```python
  def identifiability_issues(
      design, implementation=None, plan_conditions=(),
      *, code_values=None, sources=None, changepoints=(),
      evaluation_range=None,
      condition_aliases: Mapping[str, str] | None = None,
  ) -> list[IdentifiabilityIssue]:
  ```

- 当 `plan_conditions` 为空时**保持旧语义**：仍在 `if conditions:` 处跳过 controls/baselines 引用检查（不因为归一化或 alias map 引入新错误）。
- 当非空时，对 `_control_refs(controls)` 与 `_refs(baselines)` 的每个 `ref` 依次解析：
  1. **exact**：`ref in raw_conditions` → 匹配（旧行为第一优先）；
  2. **normalized**（仅 `IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED=True`）：`canonical_condition_key(ref)` 非空且 in `normalized_conditions` → 匹配；
  3. **alias**（仅 `IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED=True` 且 S-2 提供 map，见 §3.2）→ 匹配；
  4. 否则保持原 `identifiability_control_not_in_plan` / `identifiability_baseline_not_in_plan` issue 的 `code`、`subject`、`detail`、顺序不变。
- `plan_conditions()` 公开返回值保持为原始字符串列表（不去重/不改写/不改变排序），避免破坏调用方与 P-367 语料；归一化只在 resolver 内部使用。
- 不修改 `identifiability_issues` 其他判据（metric/tolerance/implementation/scenario 等）与 `IdentifiabilityIssue` 数据类。

**回退**：`IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED=False` 时 resolver 只保留 exact 集合判断；不调用 `canonical_condition_key` 结果、不改变任何错误码/顺序/返回结构，逐字恢复 C-19 前行为。

### 3.2 S-2 显式 `plan_ref` 映射与提示词契约

**文件**：[identifiability.py](../../researchclaw/pipeline/identifiability.py)、[shared.py](../../researchclaw/prompts/shared.py)

**常量**：

```python
IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED = True
```

**蓝图字段契约（U-3 裁决）**：

- 在蓝图顶层 `conditions:` 每个条目增加可选字段 `plan_ref`：
  ```yaml
  conditions:
    - name: euclidean_embedding_instead_of_frechet
      plan_ref: "use Euclidean embedding instead of Frechet"
      class: EuclideanMonitor
      description: ...
  ```
- `name` 仍为条件 ID（供代码 `REGISTRY`、`identifiability` 引用、`results.json` 使用）；`plan_ref` 必须是 Stage 09 `exp_plan` 中 `baselines/proposed_methods/ablations` 的**原始条件名逐字复制**（大小写/空格/连字符不改）；两者配对构成显式条件身份映射。
- `plan_ref` 是可选字段：旧蓝图没有该字段时不硬失败，退化到 S-1 归一化 + 既有精确匹配；`plan_ref` 存在但目标不在 plan 条件集中时仍 fail-closed（不得凭空接受）。

**纯函数接口**：

```python
def blueprint_condition_aliases(
    blueprint: Mapping[str, Any] | None,
) -> dict[str, str]:
    """从 blueprint['conditions'] 提取 {条件 name/id: plan_ref}。

    条目可以是 mapping；使用 name（或 id）作为键，plan_ref 作为值；
    仅保留两者均为非空字符串且去首尾空白后非空的条目；重复 name 保留首个；
    非 mapping/格式非法条目静默跳过，不抛异常。
    """
```

**解析器接入**：

- `evaluate_blueprint(blueprint, sources, plan_conditions, ...)`：
  - 当 `IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED=True`：调用 `blueprint_condition_aliases(blueprint)` 得到 map，并作为 `condition_aliases=` 传入 `identifiability_issues(...)`；
  - 当 `False`：不调用 helper、不传 alias map（即使蓝图含 `plan_ref` 也忽略，恢复 C-19 前行为）。
- `identifiability_issues(..., condition_aliases=...)` 在 resolver 中按以下顺序使用 alias 映射：
  1. 取 `ref` 原始字符串作为 key 查 map；若无且 S-1 开启，用 `canonical_condition_key(ref)` 查 map（支持 ref 大小写/分隔符差异）；若存在 `condition_aliases` 但 S-2 关闭则直接忽略；
  2. 得到 `target = alias_map[key]`；**要求** target 本身在 plan 条件集中：`target in raw_conditions`（exact），或（S-1 开启时）`canonical_condition_key(target) in normalized_conditions`；否则不匹配（fail-closed）；
  3. 匹配成功仅改变成员判定结果，不修改 `ref`/`subject`/错误码；未匹配仍报告原 `ref`。
- 与 S-1 的独立性：
  - S-1 关/S-2 开：resolver 的 exact 与 alias 映射使用精确 key/target 匹配；alias 可用但大小写/分隔符归一化关闭；
  - S-1 开/S-2 关：resolver 只用 exact + canonical，不使用 `plan_ref`；
  - 两者都关：与当前 `main` 完全一致（C-19 场景 4 条 issue 仍复现）。
- 提示词/示例（U-3 必要配套，不改变运行时判定）：
  - 在 [shared.py](../../researchclaw/prompts/shared.py) 的蓝图 Requirements §13 IDENTIFIABILITY BLOCK 增加明确要求：顶层 `conditions` 每个条目必须提供 `plan_ref`，逐字复制 experiment plan 中 `baselines`/`proposed_methods`/`ablations` 的对应条件名；`identifiability` 的 `controls.*.condition_ref` / `baselines` 仍引用条件 `name`（条件 ID），由 `plan_ref` 建立映射。
  - 更新 shared.py 中蓝图 YAML 示例的 `conditions:` 条目，展示 `name: condition_id_snake_case` + `plan_ref: "<exact plan condition name>"` 配对；避免示例只出现 snake_case 占位造成误解。
  - 不修改 `experiment_design` 提示词的实验计划命名要求（plan 名称仍应可读、面向论文）；不新增 schema 必填校验，避免破坏旧蓝图与既有 prompt 测试。

**回退**：`IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED=False` 时不构建/不消费 `condition_aliases`；`blueprint_condition_aliases` 可保留为未被调用的纯函数（或无调用），无新增日志/报告字段；提示词文本仍可保留（提示词更明确但不改变门禁语义），若需完全回退提示词可独立 revert shared.py 文本（不涉及运行时开关）。

### 3.3 D-3 / U-4 双提取器边界裁决（非机制单元）

- `identifiability.plan_conditions` 负责 B-42 可识别性对账的条件名集合（`baselines ∪ proposed_methods ∪ ablations` 原始名称）；`stage10_alignment._plan_conditions` 负责 alignment 的**嵌套 `conditions:` 键**抽取，服务于 `condition_count_low` 旧检查（`_code_conditions` 正则语义与 `REGISTRY` 不兼容）。
- 本批明确**不合并/不改写** `stage10_alignment._plan_conditions`；T1 测试需锁定 alignment 现有 `test_stage10_alignment.py` 行为零回归，并在实现注释/文档中保留用途差异说明；未来如需统一，另立批次处理 `_code_conditions` 与对齐口径。
- 该裁决解决 RESEARCH U-4：不引入跨模块行为变更风险，避免把 C-19 命名修复扩大为 alignment 条件计数重构。

---

## 4. 接口、错误语义与兼容矩阵

### 4.1 公共接口变化（全部向后兼容）

- 新增常量：`IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED`、`IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED`（均默认 `True`）。
- 新增纯函数：`canonical_condition_key(value) -> str`、`blueprint_condition_aliases(blueprint) -> dict[str, str]`。
- `identifiability_issues(...)` 新增 keyword-only `condition_aliases: Mapping[str, str] | None = None`；位置参数与原 keyword 参数不变、默认行为通过开关控制。
- `evaluate_blueprint(...)` 返回结构不变（`status/issues/warnings/codes/detail`）；`write_identifiability_report` payload 键集合不变。
- 不新增错误码；未匹配时仍输出 `identifiability_control_not_in_plan` / `identifiability_baseline_not_in_plan`，`detail` 格式不变。

### 4.2 兼容/回退矩阵

| 场景 | S-1 开/S-2 开（默认） | S-1 关/S-2 开 | S-1 开/S-2 关 | S-1 关/S-2 关（旧行为） |
|---|---|---|---|---|
| plan `CUSUM` vs ref `cusum` | exact 不中 → canonical 中 → pass | canonical 关 → alias 无 → fail | canonical 中 → pass | fail（恢复 C-19） |
| plan `tau-KL coarse screening` vs ref `tau_kl_coarse_screening` | canonical 中 → pass | fail | canonical 中 → pass | fail |
| plan `use Euclidean...` + 蓝图 condition `plan_ref` vs ref `euclidean_embedding_instead_of_frechet` | alias→target exact 中 → pass | alias 精确中 → pass | S-2 关 → alias 忽略 → fail | fail |
| plan_ref 指向不存在的 plan 条件 | fail-closed | fail-closed | fail-closed | fail-closed |
| 旧蓝图无 `plan_ref`、条件名原本精确一致 | pass（exact） | pass（exact） | pass（exact） | pass（exact） |
| `plan_conditions` 为空 | skip checks（旧语义） | skip checks | skip checks | skip checks |
| 真正不存在的 ref（无归一化/别名匹配） | fail-closed 原错误码 | fail-closed | fail-closed | fail-closed |

---

## 5. 被拒绝的替代方案（含代价）

| 方案 | 拒绝理由与代价 |
|---|---|
| 只改提示词要求 `condition_ref` 与 plan 名称一致 | 提示词无约束力；S-8/S-11；模型仍可能归一化或压缩命名；无法确定性单元测试 |
| 只在 `identifiability` 里做 slug 归一化 | 可解决当前 4 条 controls/baselines 引用，但不能覆盖 `use Euclidean embedding instead of Frechet` ↔ `euclidean_embedding_instead_of_frechet` 等语义压缩型条件名；必要但不充分，故作为 S-1 一部分 |
| 模糊语义匹配/编辑距离/嵌入相似度 | 语义相似不等于同一实验条件，可能放行未实现条件、破坏可识别性门禁审计价值；需要新依赖且不可确定性测试 |
| 自动删除 `use ... instead of ...` 等停用词/猜测缩写 | 规则不通用、可能误匹配真实不同条件（如不同顺序的消融）；属于猜测语义，拒绝 |
| 在 `identifiability` 中放宽或删除 controls/baselines 成员检查 | 放过真正缺失的对照/基线条件，削弱 B-42 契约；拒绝 |
| 修改 Stage 09 plan 生成提示词把条件名强制改成 snake_case | 影响论文展示/命名质量且无法保证所有历史 plan/新模型一致；不能解决旧 plan 或显式语义压缩名；保留自然语言名 + 蓝图 `plan_ref` 映射更稳 |
| 统一 `stage10_alignment._plan_conditions` 为 identifiability.plan_conditions | 会把 `baselines/proposed/ablations` 注入 alignment 条件计数检查，而 `_code_conditions` 不识别 `REGISTRY`，可能引入 `condition_count_low` 误报；超出 C-19 根因，拒绝 |
| 引入 RapidFuzz/语义模型等第三方库 | 违反零新增依赖/离线约束且增加不确定性；拒绝 |

---

## 6. 不变式与验证口径

### 6.1 不变式（I-1..I-8）

- **I-1**：P-367 既有 20 例语料、错误码、subject/detail 文案、空 plan 跳过、report payload 键集合与 `identifiability` gate 注册/顺序/exit_class 全部保持不变。
- **I-2**：零新第三方依赖；S-1/S-2 仅使用 stdlib（`unicodedata`、`re`，以及既有 YAML）；纯函数无 I/O。
- **I-3**：两个回退开关独立；置 `False` 后对应能力完全 no-op（无新增解析、无日志/diag/报告字段）；双关时与当前 `main` 字面行为一致；禁止环境变量/哨兵值替代常量门控。
- **I-4**：`plan_conditions` 公开返回值保持原始列表；空 `plan_conditions` 继续跳过引用检查；`plan_ref` 目标必须存在于 plan 条件集合，别名/归一化都不放行真正缺失条件。
- **I-5**：S-2 别名表只来自蓝图 `conditions` 的显式 `name/id` + `plan_ref`；缺失/非法条目静默跳过不抛异常；不修改 `ref`/错误码/subject。
- **I-6**：不改 `stage10_alignment._plan_conditions`、生成代码/探针/P-396/P-395/P-393 既有机制；不改 `exit_codes.py`/`gate_registry`/CI。
- **I-7**：不改 `identifiability_report.json` 既有字段集合；不落完整代码/私网 IP/凭证；C 站文档仍用 `<C-STATION-HOST>`。
- **I-8**：S-2 提示词变更仅要求新增可选 `plan_ref` 字段及示例配对；不把缺少 `plan_ref` 变成硬失败，旧蓝图仍可通过 S-1/精确匹配。

### 6.2 T1 红→绿测试清单（建议）

| ID | 单元 | 场景（红） | 通过条件（绿） |
|---|---|---|---|
| T-S1-1 | S-1 | `canonical_condition_key` 对 `CUSUM`/`EWMA`/`tau-KL coarse screening`/`τ-KL`/`remove tau-KL coarse screening`/标点输入 | 分别归一为 `cusum`/`ewma`/`tau_kl_coarse_screening`/`tau_kl_coarse_screening`/`remove_tau_kl_coarse_screening`/`""`；确定性可重复 |
| T-S1-2 | S-1 | plan 使用 `CUSUM`、`EWMA`、`tau-KL coarse screening`、`remove tau-KL coarse screening`，design refs 使用 `cusum`/`ewma`/`tau_kl_coarse_screening`/`remove_tau_kl_coarse_screening` | 4 条 C-19 issue 消失，`identifiability_issues` 为空；`evaluate_blueprint` pass |
| T-S1-3 | S-1 | 真正未在 plan 中出现的 ref（如 `missing_condition`） | 仍产出原 `identifiability_control_not_in_plan`/`identifiability_baseline_not_in_plan`，错误码/subject/detail 不变 |
| T-S1-4 | S-1 | `IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED=False` + T-S1-2 场景 | 恢复 C-19 的 4 条 issue（旧行为），无新日志/diag |
| T-S1-5 | S-1 | `plan_conditions=[]` / 空 plan | 跳过引用检查（保持 P-367 既有语义） |
| T-S1-6 | S-1 | 本地只读重放现场 `exp_plan.yaml` 与 C-19 blueprint identifiability 块（fixture） | 默认配置下 4 条 issue 清零；关闭 S-1 后重新出现 4 条 |
| T-S2-1 | S-2 | plan 含 `use Euclidean embedding instead of Frechet`，蓝图 `conditions` 条目 `name: euclidean_embedding_instead_of_frechet, plan_ref: "use Euclidean embedding instead of Frechet"`，design ref 使用该 condition ID | 默认（S-1+S-2）pass；仅 S-1 无 S-2 仍 fail；仅 S-2 无 S-1 在精确 plan_ref 时 pass |
| T-S2-2 | S-2 | 蓝图 `plan_ref` 指向 plan 中不存在名称 | 仍 fail-closed（原错误码），不得仅因有 `plan_ref` 就通过 |
| T-S2-3 | S-2 | 旧蓝图无 `plan_ref`/畸形 conditions 条目/非 mapping | 不抛异常；退化到 S-1/精确匹配；旧精确用例仍 pass |
| T-S2-4 | S-2 | `IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED=False` + T-S2-1 语义压缩场景 | 忽略 `plan_ref`，退回 S-1/精确；语义压缩仍未匹配时 fail-closed |
| T-S2-5 | S-2 | 双开关均 False + C-19 fixture | 与当前 `main` 输出逐项一致（4 条 issue、payload 键集合不变） |
| T-S2-6 | S-2 | 源码/提示词守卫：`shared.py` 蓝图 §13 与 YAML 示例 | 包含 `plan_ref` 要求与 `name`+`plan_ref` 示例；旧提示词无冲突性删除（不强制 plan_ref 必填导致旧蓝图失败） |

### 6.3 命令与门禁（T1 实施批执行）

- 定向：`python -m pytest tests/test_p397_identifiability_condition_keys.py -q`（T1 新建，名称可按实施确定）
- 回归：`python -m pytest tests/test_p367_identifiability_gate_u3.py tests/test_p363_identifiability_gate.py tests/test_p368_identifiability_draft_review.py tests/test_p372_onsite_identifiability_fixes.py tests/test_p373_identifiability_execution_path.py tests/test_p374_stage09_plan_recovery.py tests/test_p380_eval_scenario_contract.py tests/test_p381_eval_scenario_templates.py tests/test_p382_eval_quality_report.py tests/test_p383_eval_not_identifiable_scope.py tests/test_stage10_alignment.py -q`
- 全量：`python -m pytest -q`（当前基线 5533 passed / 6 既有环境性失败 / 111 skipped；T1 不得新增失败）
- 本批（P-397 DESIGN）门禁：`dc_validator`、`step_enforce`（本地 + `--base main`）、`spec_runner step-gate --session specwf-p397-identifiability-condition-keys --expect research design implement verify finalize`、`verify-anchor`、`console_gen --check`、`repo_stats --check`、`private_config_check`、`grandfather_gate`、`ci_coverage_check`、`rework_graph_check`、`blackbox_check`、`code_agent_wiring_check`、`roadmap_coverage_check`。

---

## 7. 与既有约束对账及建议实施顺序

### 7.1 与既有约束对账

| 约束 | 对账 |
|---|---|
| 零新增第三方依赖 | 仅 stdlib `unicodedata`/`re`；无新包 |
| 不改退出码/门禁/pre-commit/CI | 不改 `identifiability` gate 名称/顺序/exit class；不新增错误码/报告键 |
| 保留既有机制语义 | 仅改 `identifiability.py` 成员解析与 `shared.py` 提示词；不动 P-396/P-395/P-393/P-384/P-375/P-262 代码、不改 `stage10_alignment._plan_conditions` |
| 既有文档/门禁/Spec workflow | 本批创建/更新 RESEARCH+DESIGN、PROGRESS P-397 行、session、派生视图；不改代码/测试；T1 再落 IMPLEMENTATION/CHECKLIST |
| 不得出现私网 IP/凭证 | `<C-STATION-HOST>` 代指；无凭证/私网地址 |
| 既有 dirty 文件/未跟踪产物 | 不触碰；不修改 `researchclaw/data/code_search_cache/` |

### 7.2 建议实施顺序（后续 T1）

1. **T1-a（S-1）**：在 `identifiability.py` 添加 `canonical_condition_key`、resolver、开关与 `identifiability_issues` 接入；先写 T-S1-1..T-S1-6 红测（C-19 fixture 4 条 issue 清零、未匹配 fail-closed、关闭恢复 4 条）。
2. **T1-b（S-2）**：添加 `IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED`、`blueprint_condition_aliases`、`evaluate_blueprint` wiring 与 `condition_aliases` 参数；更新 `shared.py` §13 与 YAML 示例；写 T-S2-1..T-S2-6 红测（语义压缩消融映射、别名缺失 fail-closed、旧蓝图兼容、开关独立组合）。
3. **回归与全量**：跑 11 个 identifiability/alignment 相关测试文件 + 全量 pytest，确认 P-367 20 例语料、report payload 键集、stage10_alignment 旧行为零回归；随后跑 Spec 全门禁并按惯例安排后续 C 站复验（另行登记）。

---

## 8. 未决项裁决与回退（四元块摘要）

| 编号 | 决策 | 主要判据 | 回退/关闭 | 未决项 |
|---|---|---|---|---|
| D-1 / S-1 | 新增 `canonical_condition_key`（NFKC + casefold + τ→tau + 非 word→`_` 折叠），`identifiability_issues` 解析顺序 exact → canonical → alias；不改变错误码/空 plan 跳过 | C-19 4 条 issue 归一化后清零；未匹配仍 fail-closed；关闭开关恢复 C-19 4 条；P-367 20 例零回归 | `IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED=False` | 未来如出现其他符号/语言条件名，按新证据扩展规则，不在本批猜测 |
| D-2 / S-2 | 蓝图 `conditions[].plan_ref` 显式映射 plan 原始名 ↔ 条件 ID；`evaluate_blueprint` 构建 alias map；`shared.py` 提示词/示例要求 `plan_ref`；旧蓝图无字段退化归一化 | 语义压缩消融 `use Euclidean...` 映射后通过；`plan_ref` 指向不存在条件 fail-closed；无 `plan_ref` 旧蓝图兼容；开关关闭恢复旧行为；提示词源守卫通过 | `IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED=False`（提示词文本可独立 revert） | `plan_ref` 字段名/示例的 T1 prompt 测试与旧 prompt 测试校准；不改 experiment_design 命名要求 |
| D-3 / U-4 | 保留 `stage10_alignment._plan_conditions` 语义不与 identifiability 合并；明确两函数用途边界 | alignment 既有 `condition_count_low` 测试零回归；不使用 baselines/proposed/ablations 触发 alignment 计数误报 | 不改代码（非机制单元） | 未来若统一需同时重构 `_code_conditions` 并另立批次 |
| 后续观察（不在本批） | C 站复验（验证 S-1/S-2 在 C-19 同类随机生成下通过 `identifiability`）；若出现其他条件引用位置（如 evaluation_scenario）再评估扩展 resolver | 先保证 C-19 根因与 P-367 语义零回归 | 不引入开关（观察项） | T1 实施后另行安排 C 站现场复验并登记 |

## 9. 结论

C-19 根因由“自然语言 plan 条件名 ↔ 蓝图/代码 snake_case 条件 ID 无规范化/显式映射 + 门禁精确成员检查”共同造成。本设计以两个可独立回退的小范围单元解决：**S-1 确定性条件键归一化**覆盖常见大小写/分隔符/τ-tau 形态；**S-2 显式 `plan_ref` 映射 + 提示词契约**覆盖语义压缩型条件名并建立 plan↔ID 审计链；同时明确不模糊匹配、不削弱 fail-closed、不合并 alignment 提取器。后续 T1 按 [RESEARCH.md](./RESEARCH.md) 证据与 §6 红→绿测试清单实施，完成后再安排 C 站复验。
