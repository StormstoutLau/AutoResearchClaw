---
id: arc-evidence-verification-split-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-15
depends: [arc-crossref-layer-derivation-CHECKLIST]
upstream: arc-identifiability-gates-and-forced-tooling-RESEARCH
---

# 调研：拆分 `verified` 为存在性与内容核验两维（Q-3′ S1）

> **Spec 步骤**：T1（改运行时 + 测试）。
> **来源**：[B-42 §9.2 Q3S1/Q3S2/Q3S4 裁决](../arc-identifiability-gates-and-forced-tooling/RESEARCH.md#92-q-3--r-1--r-3-裁决2026-12-15-第二轮修订p-353-取证后)、[findings §10](../arc-identifiability-preflight-findings/RESEARCH.md#10-b-42-第二轮修订q-3--r-1-已裁决r-2--r-3-登记)。
> **任务**：P-356。

## 1. 问题

`verified` 是一个**被重载的布尔**：写入侧表示「工具返回了这个 ref」，读取侧却被当作「该来源支持该断言」。

| 位置 | 现状 | 锚点（修复前） |
|---|---|---|
| 写入（工具聚合） | `"verified": bool(item.get("ref"))` | `research_tools.py` L273 |
| 写入（代码搜索） | `"verified": bool(html_url or full_name)` | `research_evidence.py` L111 |
| 读取（校验） | `if not source.get("verified"): "source not verified"` | `research_evidence.py` L33 |

后果：**内容的支持性没有任何字段承载**。一个只被检索到、从未读过正文的来源，与一个已回原文核对过的来源，在数据上不可区分。

## 2. 裁决要求

| 裁决 | 要求 |
|---|---|
| Q3S1 | 拆 `existence_verified` + `content_verified`；原 `verified` 保留为前者**别名**，避免既有 fixture 破裂 |
| Q3S2 | 门禁分层：所有 source 须存在性；**T1 方法学结论**类断言额外须 ≥1 条内容核验 |
| Q3S4 | 适用范围收窄：编造判红主要作用于**文档断言**；Stage 10 的 `research_evidence.json` 只需补 `content_verified`，不重做存在性判定 |

**本批范围 = S1（数据结构与兼容）**。Q3S2 的「T1 方法学结论额外要求内容核验」是门禁行为变更，留 S2；`content_verified` 目前无任何写入方（回原文核验未实现），若 S1 就设硬门会**立刻 strand 所有 run**——与 P-348 的教训同类。

## 3. 外部依据

| # | 来源 | Layer | 用途 |
|---|---|---|---|
| S-1 | [B-42 §9.2](../arc-identifiability-gates-and-forced-tooling/RESEARCH.md#92-q-3--r-1--r-3-裁决2026-12-15-第二轮修订p-353-取证后) | T1（仓内） | 裁决口径 |
| S-2 | [findings §8.1](../arc-identifiability-preflight-findings/RESEARCH.md#81-e-a1-端点能力-probe) / [§10](../arc-identifiability-preflight-findings/RESEARCH.md#10-b-42-第二轮修订q-3--r-1-已裁决r-2--r-3-登记) | T1（仓内） | 前置发现：ref 全来自工具返回 |
| S-3 | [P-348 记录](../../docs/PROGRESS.md)（metric gap 由硬门降 WARN） | T1（仓内账本） | 「无写入方就设硬门会 strand 每个 run」的先例 |

## 4. 非目标

- 不实现 `content_verified` 的写入（回原文核验），无 `fetch_url` 内容匹配。
- 不在 `_validate_source` 中强制 `content_verified`（属 S2）。
- 不改 `layer` 判据（P-355 已完成）。
- 不改 `research_evidence.json` 的文件结构版本。
