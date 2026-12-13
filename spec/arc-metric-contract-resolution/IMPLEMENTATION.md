---
id: arc-metric-contract-resolution-IMPLEMENTATION
type: design
version: 1.2
status: draft
date: 2026-12-13
depends: [arc-metric-contract-resolution-DESIGN, arc-metric-contract-resolution-RESEARCH]
upstream: arc-metric-contract-resolution-DESIGN
---

# 实施文档：Stage 12 指标契约解析贯通（P-348）

> **Feature**: Stage 12 指标契约解析贯通
> **批次档位**: T1（运行时契约变更）
> **Spec 步骤**: Step 5（本文档；Step 6 幻觉抑制审查待执行）
> **基于设计**: [DESIGN.md](./DESIGN.md) v1.5
> **基于调研**: [RESEARCH.md](./RESEARCH.md) v1.0

---

## 1. 实施概述

本批把 Stage 12 的主指标解析从「读 `config.experiment.metric_key` 字面量」改为「四档优先级链 + 形态归一 + 层级区分」，并把占位符与缺声明变成**显式失败 / 显式留痕**。代码改动集中在四处：`pipeline/metric_contract.py`（新增解析与归一函数）、`pipeline/codegen_evidence.py`（新增公共 `plan_metric()`）、`pipeline/stage_impls/_execution.py`（Stage 12 出口接线）、`pipeline/stage_impls/_experiment_design.py`（Stage 09 缺声明降级为 WARN）。

**硬边界**（与 DESIGN §3 一致）：不改 Stage 10 生成链、不改 `validate_metrics` 的阈值与判定、不新增第三方依赖、不引入开关（始终激活）。

**本批的两次失败面**（回退点见 §7）：

1. **解析面**：Stage 12 的 `metric_key` 实参由 `config.experiment.metric_key` 改为 `resolve_contract_metric(...)` 的结果；
2. **留痕面**：Stage 09 的缺指标由 `PAUSED` 降为 `WARN` + 独立文件落账。

---

## 2. 工程细节

### 2.1 技术栈

| 组件 | 技术 | 版本 | 验证状态 |
|------|------|------|---------|
| 语言 | Python | 3.11+ | ✅ |
| 依赖管理 | pyproject.toml | - | ✅ |
| YAML | PyYAML（既有） | 见 pyproject | ✅ 已在用（`metric_contract.py` / `_experiment_design.py`） |
| 第三方新增 | **无** | - | ✅（RESEARCH §2.5 已核） |

### 2.2 依赖版本验证

| 依赖 | 声明版本 | PyPI 最新 | 兼容性 | 验证方式 |
|------|---------|----------|--------|---------|
| PyYAML | 既有声明未变 | 不适用（本批不改声明） | ✅ | 本批零新增依赖，无需查询 |

> **诚实边界**：本批**没有**任何需要向 PyPI 查证的依赖版本（零新增）。§2.2 因此为空表而非「已验证全部一致」。

### 2.3 文件结构

```
researchclaw/pipeline/
├── metric_contract.py          # 扩展：承接指标名原语 + plan_metric() 迁入 + 解析/归一/层级/方向
├── codegen_evidence.py         # 变更：3 个指标名原语下沉至 metric_contract，改模块级引入；其余不动
└── stage_impls/
    ├── _code_generation.py     # 变更：_plan_metric 迁出，改调公共 plan_metric()
    ├── _execution.py           # 变更：Stage 12 出口接线 + 审计字段写入
    └── _experiment_design.py   # 变更：缺指标由 PAUSED 降为 WARN + 独立文件落账
tests/
├── test_metric_contract.py            # 既有（P-247/P-256/P-270），不得回退
└── test_p348_metric_contract.py       # 新增：本批定向用例
```

> **与 DESIGN §4.1 表格的调和（v1.3 用户裁决：消除延迟 import）**：指标名原语不再留在 `codegen_evidence.py`，而是**下沉**到更底层的 `metric_contract.py`；`codegen_evidence.py` 改为模块级引入。这样依赖只有 `codegen_evidence → metric_contract` 一个方向，两模块之间不存在环，**不需要任何函数体内延迟 import**。`plan_metric()` 也随之落在 `metric_contract.py`（不再落 `codegen_evidence.py`）。已落地代码见 §11 末行读数。

---

## 3. 模块实施

### 3.1 `pipeline/metric_contract.py`（扩展）

#### 职责

持有指标名原语（`PLACEHOLDER_METRIC` / `normalize_metric` / `is_placeholder_metric`，v1.3 自 `codegen_evidence` 下沉）与 `plan_metric()`（v1.3 自 `_code_generation._plan_metric` 迁入）；解析主指标名（四档优先级链）、归一名称形态、区分值所属层级、解析方向、留痕。

#### 接口签名

```python
# 来自 DESIGN.md §5.1-§5.4
@dataclass(frozen=True)
class MetricResolution:
    key: str
    source: str
    placeholder_seen: bool
    candidates: tuple[str, ...]

@dataclass(frozen=True)
class LayerSelection:
    layer: str                 # "path" | "mean" | "top" | ""
    matched_key: str
    values: tuple[float, ...]

def resolve_contract_metric(run_dir: str | Path, config: Any) -> MetricResolution: ...
def candidate_keys(name: str) -> tuple[str, ...]: ...
def metric_values_tagged(
    metrics: Mapping[str, Any], candidates: Sequence[str],
) -> list[tuple[str, str, float]]: ...
def select_layer(tagged: Sequence[tuple[str, str, float]]) -> LayerSelection: ...
def resolve_contract_direction(run_dir: str | Path, config: Any) -> tuple[str, str]: ...
```

#### 实施要点

- **既有 `metric_values(metrics, metric_key)` 签名逐字不动**（DESIGN §9.1）；新增 `candidates` 参数走**新函数** `metric_values_tagged`，避免改动既有调用点语义（`metric_contract.py` L108、`_execution.py` L1016/L1019 三处调用保持原样）。
- **四档链**（`resolve_contract_metric`）：

  | 档 | 读点 | 命中条件 | `source` |
  |---|---|---|---|
  | 1 | `stage-10/metric_source.json` → `metric` | 非空且非占位符 | `metric_source` |
  | 2 | `stage-09/exp_plan.yaml` → **公共 `plan_metric()`** | 非空（`plan_metric` 内部已跳过占位符） | `exp_plan` |
  | 3 | `stage-11/metric_expectation.json` → `metric` | 非空且非占位符 | `expectation` |
  | 4 | `config.experiment.metric_key` | 非空且非占位符 | `config` |

  四档全失败 → `key=""`、`source="missing"`、`placeholder_seen=True`（若链上任一档见到过占位符）。
- **EH-1 / EH-3**：第 1 档 JSON 坏、第 2 档 YAML 坏 → 记 `logger.warning` 并回退下一档，**不中断**。
- **候选集**（`candidate_keys`）：对 `Change-point detection F1 score` 产出 `("Change-point detection F1 score", "change_point_detection_f1_score", "f1")`。
  规则：① 原名；② `normalize_metric` 全名（小写 + 空白/连字符 → `_`）；③ 去尾部 `score|metric|value` 后取最后语义段 → 去非字母数字 → 小写。空串 / 纯符号 → 空元组。
- **匹配与歧义**（`metric_values_tagged`）：对每个候选，沿用既有三形态（精确 / `<prefix>/<candidate>` / `<candidate>_mean`）收集数值，布尔与非数值跳过；返回 `(matched_key, layer, value)`，`layer ∈ {top, path, mean}`。
  **唯一性**：若 ≥2 个**不同**候选各自命中，且其数值集合不同 → 由调用方报 `metric_ambiguous`（EH-2）；数值集合相同则取候选序中第一个（确定性，I-3）。
- **层级短路**（`select_layer`）：`path` 非空 → 只用 `path`；否则 `mean` → 只用 `mean`；否则 `top`；三层全空 → 空选择（`layer=""`，**不抛异常**）。
- **方向**（`resolve_contract_direction`）：蓝图 → `exp_plan.direction` → `expectation.direction` → `config.experiment.metric_direction`；全缺失时用 config 兜底值（`minimize`/`maximize` 二选一，config 校验保证合法）并返回「是否兜底」标记供调用方留痕。

#### 低效操作排除

| 潜在低效 | 排除措施 |
|---|---|
| 每个候选各扫一次结果字典（O(候选×结果)） | 单趟遍历结果字典，对每个键计算其所属候选（候选数 ≤3，结果键 ~200，实际 <1 ms） |
| 每次调用都重载蓝图 / 重解析 YAML | 第 1 档读已落盘的 `metric_source.json`；第 2 档只在第 1 档未命中时解析一次 |
| 方向解析重复读同一文件 | 四档顺序短路，命中即返回 |

### 3.2 `pipeline/codegen_evidence.py`（符号下沉，不新增函数）

#### 职责

把指标名原语交给更底层的 `metric_contract`，自身只保留 Stage 10 专属逻辑（`resolve_metric` / `check_metric_consistency` / 各 evidence gate）。

#### 变更内容

```python
# 自 metric_contract 引入（本模块内部使用；同名属性仍可从本模块取到，调用方无需改）
from researchclaw.pipeline.metric_contract import (
    is_placeholder_metric,
    normalize_metric,
    validate_metrics,
)
```

#### 实施要点

- **下沉而非复制**：`PLACEHOLDER_METRIC` / `normalize_metric` / `is_placeholder_metric` 的定义从本模块**删除**，改由 `metric_contract` 持有——同一语义不出现两份实现（D-348-9 的同一约束）。
- **零调用方改动**：`_experiment_design.py` / `_code_generation.py` / `stage10_preflight.py` / `entrypoint_checkpoint.py` 仍 `from researchclaw.pipeline.codegen_evidence import ...`，符号经本模块的模块级 import 依然可取到。
- **零延迟 import**：本模块不再需要任何函数体内 import；`metric_contract` 侧也不 import 本模块，环不存在（见 §7.1）。

### 3.3 `pipeline/stage_impls/_code_generation.py`（函数迁出 + 调用改名）

- 删除私有 `_plan_metric`（原 L157-L191），改为 `from researchclaw.pipeline.metric_contract import plan_metric`。
- 调用点只有一处（Stage 10 的 metric 解析点 `_plan_metric_name = plan_metric(exp_plan)`）；其结果再写入 `metric_source.json` 的 `plan_metric` 字段（v1.2 按 ADD 审计 P3-3 更正「两处」表述）。
- `metric_source.json` 的写入结构**逐字不变**（`metric`/`source`/`config_metric`/`plan_metric`/`blueprint_metric` 五字段），Stage 12 第一档直接消费它。

### 3.4 `pipeline/stage_impls/_execution.py`（Stage 12 出口接线）

#### 职责

Stage 12 用解析结果替换 config 字面量，并把审计字段写进 `stage-12/metric_contract.json`。

#### 实施要点

- 替换点：`_validate_metrics(..., metric_key=config.experiment.metric_key, ...)`（L1002-L1014）。
- **接线顺序**：
  1. `resolution = resolve_contract_metric(run_dir, config)`；
  2. `resolution.key == ""` → 显式失败，**不进入** `validate_metrics`：链上出现过占位符（`placeholder_seen` 或 config 为占位符）判 `metric_placeholder`（EH-7），否则判 `metric_declaration_missing`（EH-6，`detail` 带 config 值）。二者互斥（v1.1 按 ADD 审计 P2-3 澄清）；
  3. `candidates = resolution.candidates`，`tagged = metric_values_tagged(effective_metrics, candidates)`；≥2 个不同候选命中且数值集合不同 → 失败 `metric_ambiguous`（EH-2）；数值集合相同则取候选序首个（I-3）；
  4. `selection = select_layer(tagged)`；`selection.layer == "top"` 且全为 `0.0` 且结果面存在 `n_predictions` → 失败 `metric_top_level_degenerate`（EH-5）；
  5. `metric_key = selection.matched_key or resolution.key`（**命中候选优先**：蓝图全名无法命中结果短键，见 §11 F-5），`validate_metrics` 的 `metrics` 实参为**选中层的过滤映射**（键形如 `<index>/<matched_candidate>`，以复用既有三形态匹配；无命中时传原结果面），`direction=resolve_contract_direction(...)[0]`，`source=` 沿用既有 `stdout_parsed`/`unknown` 判定（**不改** `ALLOWED_SOURCES`）。
- **阈值零改动**：`validate_metrics` 内部逻辑逐字不动（DESIGN I-4）。
- **P-256 独立复算**：`_primary_values` / `_recomputed_values` 使用**同一 `metric_key`**（命中候选；否则会复现原缺陷：一条按 `f1` 复算、一条按 `primary_metric` 复算），且 stdout 侧**只取选中层**的值——选中层在 stdout 无值时不比对（跨层比较会造出假阳性，v1.2 按 ADD 审计 P2-6 补登）。**判定逻辑与阈值不变**。
- **审计字段写入方**（DESIGN §10.3 待决 1 的裁决）：由 **Stage 12 出口**在 `_contract.to_dict()` 之后、写盘之前合并写入——因为 `MetricContractResult` 是既有数据类（`ok`/`values`/`failures`/`warnings`），改它会波及 P-247/P-256/P-270 的既有断言。

  ```json
  {
    "ok": false, "values": [], "failures": [...], "warnings": [...],
    "resolved_key": "Change-point detection F1 score",
    "resolved_source": "metric_source",
    "layer": "path",
    "matched_candidate": "f1",
    "placeholder_seen": false
  }
  ```

  写盘点仍为**同一处**（`stage_dir / "metric_contract.json"`，L1033-L1035），保证 pass 与 fail 两侧都写全五个字段（API-6）。

### 3.5 `pipeline/stage_impls/_experiment_design.py`（Stage 09 缺声明降级为 WARN）

#### 职责

把「计划无可用主指标」从 `PAUSED` 降为 `WARN` + 独立文件落账（用户裁决 Q1 = 方案②）。

#### 实施要点

- 现状：`_metric_contract_gap(plan)`（L120-L136）返回 `metrics_missing` / `metrics_placeholder`，在 L436-L473 与「缺 baselines/proposed_methods/ablations」合并触发 `StageStatus.PAUSED`。
- **改动点**（只摘出指标一项，其余 schema 缺失行为不变）：

  | 条件 | 现状 | 改后 |
  |---|---|---|
  | 缺 baselines / proposed_methods / ablations | PAUSED | **PAUSED（不变）** |
  | 指标缺失或仅占位符 | PAUSED | **WARN + 落账，管线继续** |

- **落账文件**：`stage_dir / "metric_declaration.json"`（= `run_dir/stage-09/metric_declaration.json`），内容：

  ```json
  {"metric_declaration_missing": "warn", "gap": "metrics_missing",
   "detail": "...", "stage": "09"}
  ```

  **不写 `stage_health.json`**：该文件由 executor 在 stage 结束**整体覆写**（`executor.py` L892-L904，固定 7 字段、无 warnings），stage 实现层的写入必被冲掉；`StageResult` 亦无 `warnings` 字段（`_helpers.py` L36-L48）——两处均为 DESIGN Step 4 发现 1 的依据。
- **占位符拦截只在 Stage 12**（EH-7）：Stage 09 不再因占位符失败。

---

## 4. 接口实施

### 4.1 `resolve_contract_metric`

```python
def resolve_contract_metric(run_dir: str | Path, config: Any) -> MetricResolution:
    """
    解析主指标名：metric_source > exp_plan > expectation > config。

    每档要求非空且非占位符；命中即返回。EH-1/EH-3 的坏文件只记 warning 并回退。
    """
```

**签名一致性**: 与 DESIGN.md §5.1 一致 ✅

### 4.2 `candidate_keys`

```python
def candidate_keys(name: str) -> tuple[str, ...]:
    """全名 → (原名, snake_case 全名, 末段短名)；空名返回 ()。"""
```

**签名一致性**: 与 DESIGN.md §5.2 一致 ✅

### 4.3 `metric_values_tagged`

```python
def metric_values_tagged(
    metrics: Mapping[str, Any], candidates: Sequence[str],
) -> list[tuple[str, str, float]]:
    """按候选收集数值并标注层级 (matched_key, layer, value)。"""
```

**签名一致性**: 与 DESIGN.md §5.2 一致 ✅

### 4.4 `select_layer`

```python
def select_layer(tagged: Sequence[tuple[str, str, float]]) -> LayerSelection:
    """path > mean > top 短路；全空返回空选择。"""
```

**签名一致性**: 与 DESIGN.md §5.3 一致 ✅

### 4.5 `resolve_contract_direction`

```python
def resolve_contract_direction(run_dir: str | Path, config: Any) -> tuple[str, str]:
    """返回 (direction, source)；兜底时 source="config_fallback" 以便调用方留痕。"""
```

**签名一致性**: 与 DESIGN.md §5.4 一致 ✅（DESIGN 写的是 `(str, str)`，第二元素语义在本文档明确为来源标记）

---

## 5. 兼容性

### 5.1 Python 版本兼容

| Python 版本 | 支持 | 说明 |
|------------|------|------|
| 3.11+ | ✅ | 主要目标 |
| 3.10 | ⚠️ | 需测试（本批使用 `X \| None` 注解，`from __future__ import annotations` 已启用） |

### 5.2 依赖兼容

| 依赖组合 | 兼容性 | 验证 |
|---------|--------|------|
| PyYAML + stdlib | ✅ | 已验证（既有依赖，未新增） |

### 5.3 向后兼容

- `metric_values` / `validate_metrics` / `parse_metric_expectation` / `write_metric_expectation` / `load_metric_expectation` **签名与行为逐字不变**；既有三处 `metric_values` 调用点保持原样。
- `metric_source.json` 结构不变（Stage 10 与既有消费者不受影响）。
- **唯一行为变化**：Stage 12 的指标名来源（配置字面量 → 四档链）与 Stage 09 缺指标的处置（PAUSED → WARN）。两者均由本批的失败面显式覆盖，回退方式见 §7。
- 老 run（无 `stage-10/metric_source.json`）天然回退到 config 档；除占位符被显式拒绝外，行为与现状等价。

---

## 6. 错误处理实施

| 错误场景（DESIGN §8） | 异常类型 | 处理代码 | 测试 |
|------------------------|---------|---------|------|
| EH-1 `metric_source.json` 损坏 | 无异常，warning + 回退 | `resolve_contract_metric` | `test_p348_metric_contract.py::test_eh1_broken_metric_source_falls_through` |
| EH-2 多候选命中且值不同 | `MetricIssue("metric_ambiguous", ...)` | Stage 12 出口 | `::test_t6_ambiguity_is_reported_by_stage12` |
| EH-3 `exp_plan.yaml` YAML 坏 | 无异常，warning + 回退 | `resolve_contract_metric` | `::test_eh3_broken_exp_plan_falls_through` |
| EH-4 `path` 层含非有限浮点 | `metric_non_finite`（既有码）；非数值类型视为该层未声明 | `validate_metrics` 既有路径 | 无专用用例（非有限浮点由既有 `test_metric_contract.py` 覆盖；层退避由 T-9..T-11 覆盖） |
| EH-5 仅 `top` 且全零 + 有 `n_predictions` | `metric_top_level_degenerate` | Stage 12 出口 | `::test_t12_top_level_degenerate_is_rejected` |
| EH-6 四档全失败且无占位符 | `metric_declaration_missing`（detail 带 config 值） | Stage 12 出口 | `::test_eh6_stage12_reports_declaration_missing` |
| EH-7 占位符成为最终 key | `metric_placeholder` | Stage 12 出口 | `::test_t15_stage12_rejects_placeholder_key` |
| EH-8 Stage 09 缺声明 | WARN + `stage-09/metric_declaration.json` | `_experiment_design` | `::test_t15_stage09_records_missing_metric_without_pausing` |

---

## 7. 不变式实施

| 不变式（DESIGN §7） | 实施位置 | 验证方式 |
|---------------------------|---------|---------|
| I-1 不静默 | Stage 12 出口三类显式失败 | EH-2/EH-5/EH-6/EH-7 用例 |
| I-2 唯一命中 | `metric_values_tagged` + 调用方歧义判定 | 歧义用例断言失败码与候选列表 |
| I-3 确定性 | 候选序固定 + 短路顺序固定 | 同 fixture 连续两次 `select_layer` 结果逐字相等 |
| I-4 阈值不变 | `validate_metrics` 不改 | `tests/test_metric_contract.py` 全绿 |
| I-5 单向依赖 | 依赖只有 `codegen_evidence → metric_contract`；`metric_contract` 持有指标名原语，**完全不 import `codegen_evidence`**（见 §7.1） | 静态断言（§8.3）：`metric_contract.py` 全文不含 `codegen_evidence`；两种导入顺序均可加载 |
| I-6 可审计 | `stage-12/metric_contract.json` 五字段 | API-6 用例：pass 与 fail 两侧都断言字段齐备 |

### 7.1 依赖方向的实现裁决（DESIGN §10.3 待决 2；v1.3 用户裁决：消除延迟 import）

**问题**：`codegen_evidence.py` 模块级已 `from researchclaw.pipeline.metric_contract import validate_metrics`。若 `metric_contract` 反过来在模块顶层 import `codegen_evidence`，即构成 import 环（`metric_contract → codegen_evidence → metric_contract`），加载期 `ImportError`；用函数体内延迟 import 规避则是把环藏起来，环本身仍在。

**裁决（已落地）**：把环**拆掉**而不是绕开——指标名原语 `PLACEHOLDER_METRIC` / `normalize_metric` / `is_placeholder_metric` 下沉到 `metric_contract.py`（它是更底层：只依赖 stdlib + `yaml`），`codegen_evidence.py` 改为模块级引入。结果：

1. `metric_contract` 全文**不出现** `codegen_evidence`，不存在环，**不需要任何延迟 import**；
2. 语义只有一份实现（未复制），满足 D-348-9；
3. 4 个调用方（`_experiment_design` / `_code_generation` / `stage10_preflight` / `entrypoint_checkpoint`）无需改动——它们从 `codegen_evidence` 取到的仍是同名模块属性；
4. `plan_metric()` 随之落 `metric_contract`，`_code_generation → metric_contract` 同为单向。

> 备选方案（未采用）：在 `metric_contract` 内做函数体延迟 import——环未消除、只是推迟到调用期暴露；且会在新代码里固化一处无注释可解释的 import 位置依赖。

### 7.2 回退点

| 单元 | 回退方式 | 回退后行为 |
|---|---|---|
| U-1 | Stage 12 出口 `metric_key=` 实参改回 `config.experiment.metric_key` | 回到取证态（占位符导致 `metric_missing`） |
| U-2 | 不传 `candidates`（改用 `metric_values` 旧路径） | 归一失效，短名无法命中全名 |
| U-3 | `select_layer` 短路改为「全部值合并」 | 回到 `0.0` 污染态 |
| U-4 | 移除方向解析、Stage 12 占位符拦截、Stage 09 WARN 降级 | 回到 `minimize` 兜底 + Stage 09 PAUSED |

> 各单元互不依赖：U-1 可单独上线（配合配置显式 `metric_key` 即生效）。

---

## 8. 测试策略

### 8.1 单元测试

| 模块 | 测试文件 | 测试数（计划） | 覆盖目标 |
|------|---------|---------------|---------|
| 解析 / 归一 / 层级 / 方向 | `tests/test_p348_metric_contract.py` | 29（T-1..T-17 + EH-1/2/3/5/6 + P2-6 复算 + I-3/I-4/I-5 守卫，v1.2 实测） | U-1..U-4 + EH-1..EH-8 |
| 既有契约 | `tests/test_metric_contract.py` | 既有 | 不得回退（P-247/P-256/P-270） |

### 8.2 集成测试

- Stage 12 出口接线：以临时 run 目录（`stage-09/exp_plan.yaml` + `stage-10/metric_source.json` + `stage-12/runs/*.json`）驱动，断言 `stage-12/metric_contract.json` 的五字段与失败码。
- Stage 09 降级：构造缺指标的 plan，断言 stage **不 PAUSED** 且 `stage-09/metric_declaration.json` 落账。

### 8.3 属性测试（基于不变式）

- **I-5 静态守卫**：断言 `researchclaw/pipeline/metric_contract.py` 源码中**完全不出现** `codegen_evidence`（模块级与函数体内都不允许）——防 import 环与延迟 import 回归（`::test_i5_metric_contract_never_imports_codegen_evidence`）。
- **I-4 静态守卫**：断言 `validate_metrics` / `metric_values` 函数体文本未变（对比基线 sha256）——防阈值漂移（`::test_i4_validate_metrics_body_matches_baseline`，v1.2 落地）。
- **I-3 确定性守卫**：同一 fixture 连续两次 `select_layer` / `resolve_contract_metric` 结果逐字相等（`::test_i3_selection_is_deterministic`，v1.2 落地）。
- **导入环守卫**：断言 `python -c "import researchclaw.pipeline.metric_contract, researchclaw.pipeline.codegen_evidence"` 在**两种导入顺序**下均成功——防双向顶层 import 回归。

---

## 9. 实施步骤（Step 9 TDD 顺序）

| # | 步骤 | 文件 | 红 → 绿判据 |
|---|------|------|------------|
| 1 | 公共 `plan_metric()` 迁移 | `codegen_evidence.py` / `_code_generation.py` | 既有 `test_p332_metric_contract_upstream.py` 的 4 个 `_plan_metric` 用例迁到新 import 路径后仍全绿 |
| 2 | `candidate_keys` / `metric_values_tagged` / `select_layer` | `metric_contract.py` | T-5..T-12 先红后绿 |
| 3 | `resolve_contract_metric` 四档链 | `metric_contract.py` | T-1..T-4 先红后绿（含复数 `metrics` 用例） |
| 4 | `resolve_contract_direction` | `metric_contract.py` | T-13 先红后绿 |
| 5 | Stage 12 出口接线 + 审计字段 | `_execution.py` | T-15/T-16 先红后绿；既有 `test_metric_contract.py` 全绿 |
| 6 | Stage 09 缺声明降级 | `_experiment_design.py` | T-14 先红后绿 |
| 7 | 静态守卫 + 回归 | `tests/test_p348_metric_contract.py` | I-4 / I-5 守卫全绿 |

---

## 10. 幻觉抑制审查（Step 6 Review）

> **状态**：待执行（本版为 Step 5 产出）。

### 10.1 依赖版本验证

- [x] 无新增依赖（RESEARCH §2.5）
- [x] 无虚构库或函数——`plan_metric` / `is_placeholder_metric` / `normalize_metric` / `resolve_metric` / `metric_values` / `validate_metrics` / `load_metric_expectation` 均在仓内同名存在（已逐个定位行号）
- [ ] 版本兼容性（无新增依赖，不适用）

### 10.2 接口签名验证

- [x] 四个新函数签名与 DESIGN §5.1-§5.4 一致
- [x] `resolve_contract_direction` 返回 `(direction, source)` 的第二元素语义已在 §4.5 写明（DESIGN 只写 `(str, str)`）
- [x] 无不可能的类型组合（`config: Any` 以避免 `RCConfig` 反向依赖；`run_dir` 接受 `str | Path`）

### 10.3 实施与设计对齐

- [x] 五个模块对应 DESIGN §4.1 的模块表
- [x] 五个接口对应 DESIGN §5 的接口表
- [x] 设计未覆盖项：`plan_metric()` 公共化落点、审计字段写入方、Stage 09 PAUSE 守卫降级点 —— 三项已在 §7.1 / §3.4 / §3.5 裁决并落为可执行描述

### 10.4 低效操作排除

- [x] 无 O(n²) 可优化项（候选 ≤3，结果键 ~200）
- [x] 无不必要 I/O（短路 + 复用已落盘 `metric_source.json`）
- [x] 无重复计算（方向解析短路；P-256 复算复用同一 `resolution.key`）

---

## 11. 对设计的偏离登记

| # | DESIGN 原述 | 本文裁决 | 理由 |
|---|-------------|---------|------|
| F-1 | I-5「`metric_contract` 只读 `codegen_evidence` 的公开函数」 | **指标名原语下沉**到 `metric_contract`，`codegen_evidence` 模块级引入；两模块之间无环、无延迟 import（v1.3 用户裁决） | 环的根因是「原语放在高层模块、低层要读高层」；把原语移到低层后依赖自然单向，比重试延迟 import 更彻底 |
| F-2 | §5.4 方向解析返回 `(str, str)` 未定义第二元素 | 定义为 `source`（`blueprint`/`exp_plan`/`expectation`/`config_fallback`） | 调用方需据此决定是否留痕（DESIGN §5.4 要求兜底留痕） |
| F-3 | §10.3 待决 1（审计字段写入方） | Stage 12 出口写盘前合并写入 | 改 `MetricContractResult` 会波及 P-247/P-256/P-270 既有断言（I-4） |
| F-4 | §10.3 待决 2（`plan_metric()` 落点） | `metric_contract.py`（随原语同层） | v1.3 下沉后该文件已是指标名原语的归属；`_code_generation → metric_contract` 保持单向，无需经 `codegen_evidence` 中转 |
| F-5 | §3.4 原文写「`metric_key=resolution.key`」 | 实际 `metric_key = selection.matched_key or resolution.key`，且 `validate_metrics` 的 `metrics` 实参为**选中层的过滤映射**；P-256 两侧同用该 key | 蓝图全名无法命中结果短键（`metric_values` 三形态均不匹配），且不剔除顶层退化 `0.0` 就无法满足 U-3；`validate_metrics` 本体与阈值仍逐字不动（I-4）。v1.1 按 ADD 审计 P2-5 补登 |

> 五条偏离均为**实施层的必要裁决**，不改变 DESIGN 的决策与不变式；已在 §7.1 / §10.3 / 本表留痕。
> **F-1 已落地并验证**（2026-12-13）：`metric_contract.py` 全文无 `codegen_evidence` 引用；`codegen_evidence.py` 无函数体内 import；两种导入顺序均通过；定向回归 251 passed；派生统计已刷新。

---

**Review 签字**: 待 Step 6
