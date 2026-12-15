---
id: arc-crossref-layer-derivation-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-15
depends: [arc-crossref-layer-derivation-IMPLEMENTATION]
upstream: arc-crossref-layer-derivation-IMPLEMENTATION
---

# 验收清单：layer 按被索引对象定级

> **Spec 步骤**：T1。逐项绑定 E1 证据（代码行号 / 测试输出）。

## 1. 裁决项验收

| # | 验收项 | 证据 | 结论 |
|---|---|---|---|
| C-1 | R1-1：`lookup_crossref` 从 `message.type` 推导 layer，不再硬编码 | [research_tools.py L167-182](../../researchclaw/agents/research_tools.py#L167-L182) | ✅ |
| C-2 | R1-1：四型（`journal-article` / `proceedings-article` / `book-chapter` / `posted-content`）→ T1 | `test_crossref_primary_types_are_t1`（4 参数化用例） | ✅ |
| C-3 | R1-1：其他非空类型 → T2 | `test_crossref_non_primary_types_are_t2`（3 参数化用例） | ✅ |
| C-4 | R1-2：`search_openalex` 改用 deny-list，明确非一手类型 → T2 | [L145-154](../../researchclaw/agents/research_tools.py#L145-L154)；`test_openalex_non_primary_types_are_t2`（3 用例） | ✅ |
| C-5 | R1-2：OpenAlex primary 与缺失 type 保持 T1（零回归） | `test_openalex_primary_and_missing_types_stay_t1`（3 用例） | ✅ |
| C-6 | 零回归：Crossref 缺失 type 仍为 T2 | `test_crossref_missing_type_keeps_legacy_t2` | ✅ |
| C-7 | 审计面：`type` 透传到 claim source | `test_claims_carry_object_type`；[L264-275](../../researchclaw/agents/research_tools.py#L264-L275) | ✅ |
| C-8 | R-3：`verified` 语义加 docstring 约束 | [L247-252](../../researchclaw/agents/research_tools.py#L247-L252) | ✅ |
| C-9 | 单点实现：layer 推导只有一处 | `_layer_from_object_type`（[L58](../../researchclaw/agents/research_tools.py#L58)），两个调用方复用 | ✅ |

## 2. 测试与回归

| 项 | 读数 |
|---|---|
| 定向套件 | `tests/test_p313_research_tools.py` **29 passed**（原 11 + 新 18） |
| 相关回归 | `test_p312_research_evidence.py` + `test_p313` + `test_p330_stage10_preflight.py` **51 passed** |
| 引用面 | `grep "research_tools\|claims_from_tool_calls\|lookup_crossref"` 在 `tests/` 下仅 1 个文件 |
| 依赖 | 零新增第三方依赖 |

## 3. 未覆盖与已知偏差

| # | 事项 | 处置 |
|---|---|---|
| O-1 | Crossref `standard` / `report` 等未列入裁决的类型归 T2（按 SPEC_PROCESS 的 T1 定义本可为 T1） | 保守方向（只降不升），登记为已知偏差；若后续需要，按新裁决扩 `_CROSSREF_T1_TYPES` |
| O-2 | OpenAlex deny-list 可能不全，漏网类型保持 T1 | 同保守方向，代价是可能偏宽 |
| O-3 | `verified` 仅加 docstring 约束，未改名 | 改名属 Q-3′ S1（`existence_verified` / `content_verified`），本批不做 |
| O-4 | 未在真实端点验证 Crossref 返回的 `type` 覆盖度 | 缺失即走 default_layer，行为与修复前一致，无风险敞口 |

## 4. 回退确认

删除两个常量 + `_layer_from_object_type`，两处调用改回字面量，移除 `type` 字段与 7 个测试函数即可完全回退；无数据迁移与配置项。
