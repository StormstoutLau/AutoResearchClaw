---
id: arc-crossref-layer-derivation-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-15
depends: [arc-identifiability-gates-and-forced-tooling-RESEARCH]
upstream: arc-identifiability-gates-and-forced-tooling-RESEARCH
---

# 调研：evidence layer 按被索引对象定级（R-1 实施）

> **Spec 步骤**：T1（改运行时 + 测试）。
> **来源**：[B-42 §9.2 R-1 裁决](../arc-identifiability-gates-and-forced-tooling/RESEARCH.md#92-q-3--r-1--r-3-裁决2026-12-15-第二轮修订p-353-取证后)、[findings §10](../arc-identifiability-preflight-findings/RESEARCH.md#10-b-42-第二轮修订q-3--r-1-已裁决r-2--r-3-登记)。
> **任务**：P-355。

## 1. 问题

`research_tools` 的三个检索源对 evidence layer 的赋值**按检索工具**而非**按被索引对象**：

| 工具 | 修复前 layer | 锚点（修复前） |
|---|---|---|
| `search_arxiv` | `"T1"` | `research_tools.py` L85 |
| `search_openalex` | `"T1"` 硬编码 | L106 |
| `lookup_crossref` | `"T2"` 硬编码 | L130 |
| `evidence_from_code_search` | `"T3"` | `research_evidence.py` L109 |

而 `SPEC_PROCESS.md` 的 T1 定义是「论文原文 / 标准 / 官方文档 / 源码 / 仓内文件」——**按对象类型**。同一篇期刊论文经 OpenAlex 命中是 T1、经 Crossref 命中是 T2，这是口径矛盾，不是精度差异。

## 2. 影响

| 影响面 | 说明 |
|---|---|
| 证据契约 | `validate_evidence` 要求每个 claim **≥1 T1**（`research_evidence.py` L74-78），T1 被系统性压低会让合规 claim 被判不合规 |
| Stage 10 硬失败 | 工具产出的 claim 若校验失败会 **`raise RuntimeError`**（`_code_generation.py` L3213-3216），不是 warning |
| 下游判断 | M-2「引用须可回源且可定级」依赖 layer 正确，否则「T1 方法学结论」的门禁判据失真 |

## 3. 关键约束：收紧 layer 会炸管线

`claims_from_tool_calls` 仅在 **≥2 个不同 ref** 时生成 claim（L276-279），而 `validate_evidence` 要求其中 **≥1 个 T1**。因此：

- 若把「type 缺失」也降为 T2，一个只由 Crossref 命中构成的 claim 会变成「全 T2」⇒ 硬失败。
- 这是比「T1 可能偏宽」严重得多的故障，故**零回归优先**：type 缺失时保持各工具的历史 layer（Crossref=T2、OpenAlex=T1），只对**明确识别出的非一手类型**降级。

## 4. 外部依据

| # | 来源 | Layer | 用途 |
|---|---|---|---|
| S-1 | Crossref REST API 文档：work 的 `type` 字段词表（`journal-article` / `proceedings-article` / `book-chapter` / `posted-content` / `dataset` / `peer-review` 等） | T1（官方文档） | 映射表的取值来源 |
| S-2 | OpenAlex API 文档：work 的 `type` 字段词表（`article` / `preprint` / `dataset` / `peer-review` / `supplementary-materials` 等） | T1（官方文档） | OpenAlex 的降级清单来源 |
| S-3 | `spec/SPEC_PROCESS.md` 的 T1/T2/T3 定义 | T1（仓内文件） | 定级口径的唯一真值源 |
| S-4 | [B-42 §9.2 R1-1..R1-3](../arc-identifiability-gates-and-forced-tooling/RESEARCH.md#92-q-3--r-1--r-3-裁决2026-12-15-第二轮修订p-353-取证后) | T1（仓内） | 裁决口径 |

## 5. 非目标

- 不改 `verified` 字段语义（属 Q-3′ S1，另批）；本批只加 docstring 约束（R-3）。
- 不新增 `content_verified`。
- 不改 arXiv 的 T1 赋值（arXiv 只索引预印本，按对象即 T1）。
- 不把 `standard` / `report` 等未列入裁决的类型提升为 T1（保守，登记为已知偏差）。
