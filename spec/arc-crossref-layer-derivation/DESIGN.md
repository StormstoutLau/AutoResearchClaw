---
id: arc-crossref-layer-derivation-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-15
depends: [arc-crossref-layer-derivation-RESEARCH]
upstream: arc-crossref-layer-derivation-RESEARCH
---

# 设计：layer 按被索引对象定级

> **Spec 步骤**：T1。依据 [RESEARCH](RESEARCH.md) §3 的零回归约束。

## 1. 唯一实现

新增 `_layer_from_object_type(object_type, t1_types, t2_types, default_layer)`（`research_tools.py` L58），由两个调用方共用：

| 调用方 | 映射形态 | 参数 |
|---|---|---|
| `lookup_crossref` | **allow-list**（R1-1「其他 → T2」） | `_CROSSREF_T1_TYPES`、`t2_types=None`、`default_layer="T2"` |
| `search_openalex` | **deny-list**（只降明确非一手类型） | `frozenset()`、`_OPENALEX_T2_TYPES`、`default_layer="T1"` |

单点实现保证「两实现漂移」在构造上不可发生（I-10 语义同源）。

## 2. 映射表

### 2.1 Crossref（allow-list，R1-1）

| `message.type` | layer |
|---|---|
| `journal-article` | **T1** |
| `proceedings-article` | **T1** |
| `book-chapter` | **T1** |
| `posted-content`（预印本） | **T1** |
| `dataset` / `peer-review` / `reference-entry` / 任何其他非空值 | **T2** |
| 缺失 / 空串 | **T2**（保持历史层，零回归） |

### 2.2 OpenAlex（deny-list，R1-2）

| `work.type` | layer |
|---|---|
| `dataset` / `peer-review` / `supplementary-materials` / `libguides` / `paratext` | **T2** |
| 其他任何非空值（`article` / `preprint` / `book-chapter` / `review` …） | **T1** |
| 缺失 / 空串 | **T1**（保持历史层，零回归） |

### 2.3 arXiv

`search_arxiv` 保持不变（arXiv 只索引预印本，按对象即 T1）；其返回结构无 `type` 字段。

## 3. 审计面

两个工具的结果项新增 `"type"` 字段（Crossref 为 `message.type`，OpenAlex 为 `work.type`；缺失为空串）。`claims_from_tool_calls` 把该字段透传到 claim source（L264-275），使「为何被判 T1/T2」在上游即可回指，而不是只能看到 layer 结果。

## 4. 零回归论证

| 场景 | 修复前 | 修复后 | 回归？ |
|---|---|---|---|
| arXiv 命中 | T1 | T1 | 无 |
| OpenAlex 命中，无 `type` | T1 | T1 | 无 |
| OpenAlex 命中，`type=article` / `preprint` | T1 | T1 | 无 |
| Crossref 命中，无 `type` | T2 | T2 | 无 |
| Crossref 命中，`type=journal-article` | **T2** | **T1** | **修复目标** |
| Crossref 命中，`type=dataset` | T2 | T2 | 无 |
| OpenAlex 命中，`type=dataset` | **T1** | **T2** | **收紧目标** |

既有 fixture `CROSSREF` 与 `OPENALEX` 均**无 `type` 字段**，故 `tests/test_p313_research_tools.py` 的既有断言（含 `layer == "T2"`）不改即通过。

## 5. 风险与缓解

| 风险 | 缓解 |
|---|---|
| Crossref 返回未知 type 时误降 T2，导致 claim 无 T1 ⇒ Stage 10 硬失败（`_code_generation.py` L3213-3216） | 仅「非空且不在 T1 集」才降；缺失保持历史 T2（不变），未知非空值按裁决降 T2——这是**裁决指定行为**，若现场触发则记为新失败类，不得静默放宽 |
| OpenAlex 的 deny-list 不全 | deny-list 只含明确非一手类型；漏掉的类型保持 T1（保守方向 = 不误降，代价是可能偏宽），已登记为已知偏差 |
| `type` 字段名与未来 API 变更冲突 | 读取失败即空串 ⇒ 走 default_layer 分支，行为回到修复前 |

## 6. 不变式

- I-1 单点实现：layer 推导只有 `_layer_from_object_type` 一处。
- I-2 零回归：缺失元数据不改变任何既有 layer。
- I-3 可审计：`type` 透传到 claim source。
- I-4 保守方向：只降明确非一手类型，不凭空提升。

## 7. 非目标（重申）

不改 `verified`（仅加 docstring 约束）、不新增 `content_verified`、不动 `search_arxiv`、不扩 T1 词表到 `standard` / `report`。
