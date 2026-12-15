---
id: arc-identifiability-corpus-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-identifiability-corpus-RESEARCH]
upstream: arc-identifiability-corpus-RESEARCH
---

# 设计：单表语料与结构自检

> **Spec 步骤**：T1。依据 [RESEARCH](RESEARCH.md) §3 的形态判断。

## 1. 数据结构

```json
{
  "schema_version": 1,
  "code_vocabulary": ["identifiability_control_missing", "..."],
  "families": { "<family>": { "code": "<码>", "positive": N, "negative": M } },
  "cases": [ { "id", "family", "polarity", "expected_codes", "plan", "design",
               "implementation"?, "notes" } ]
}
```

| 字段 | 语义 |
|---|---|
| `code_vocabulary` | 10 条校验码的封闭集（来自 findings §9.3），`expected_codes` 只能取其中 |
| `families[].code` | 该族的主码；`clean` 族无码 |
| `polarity` | `positive`（应报）/ `negative`（不应报）；`clean` 属 negative |
| `plan.conditions` | 条件集，供 `control_not_in_plan` / `baseline_not_in_plan` 消费 |
| `design` | 声明（controls / baselines / ground_truth / metric_definition / min_observable_effect） |
| `implementation` | 可选（thresholds / calibration_split / hyperparams） |

## 2. 16 例分布

| 族 | 正 | 负 | 用例 |
|---|---|---|---|
| control-missing | 3 | 1 | 缺阳性 / 缺阴性 / 缺基线 / 齐全 |
| metric-target-mismatch | 2 | 1 | 未声明 target / 容差与尺度不匹配 / 对齐 |
| threshold-uncalibrated | 2 | 1 | 常量无理由 / 来源非法 / 已标定 |
| split-overlap | 2 | 1 | 区间相交 / disjoint 自报 false / 不相交 |
| hyperparam-drift | 2 | 0 | 步数漂移（2000→300）/ 设计未声明 |
| clean | 0 | 1 | 全绿基线 |
| **合计** | **11** | **5** | **16** |

## 3. 自检器

`scripts/identifiability_corpus_check.py`，六条规则：

| 码 | 检查 |
|---|---|
| C-1 | 顶层 `schema_version` / `code_vocabulary` / `families` / `cases` 齐备且非空 |
| C-2 | `len(cases)` = 各族 `positive + negative` 之和 |
| C-3 | 每族 polarity 实际计数 = 声明计数 |
| C-4 | 每例 `expected_codes` 均为 `code_vocabulary` 成员 |
| C-5 | positive 例 `expected_codes` 非空；negative 例必须为空 |
| C-6 | 每例齐备 `id` / `family` / `polarity` / `expected_codes` / `plan` / `design`，且 `id` 唯一、`family` 已声明 |

退出码 0 / 1 / 2（读取或 JSON 错 fail-closed）。`check(payload)` 为纯函数，便于单测构造坏样本。

## 4. 不变式

- I-1 只读：自检器不写语料。
- I-2 封闭词表：码集合只有一处来源（`code_vocabulary`）。
- I-3 负例必在：`clean` 与各 negative 例保证可度量误报。
- I-4 不实现业务规则：`expected_codes` 是规格，不是校验结论。

## 5. 风险

| 风险 | 缓解 |
|---|---|
| 未来校验器与 `expected_codes` 不一致 | 语料是规格真值源；实施时若发现规格错误，须改语料并登记（不得在代码里绕开） |
| 单表形态不便放真实代码 | `id` 可作目录名，需要时按 case 展开为 `files/` |
| 误报率无法度量 | `clean` + 4 个 negative 例已提供基线 |
