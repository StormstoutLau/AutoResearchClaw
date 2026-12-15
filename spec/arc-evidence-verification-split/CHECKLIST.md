---
id: arc-evidence-verification-split-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-15
depends: [arc-evidence-verification-split-IMPLEMENTATION]
upstream: arc-evidence-verification-split-IMPLEMENTATION
---

# 验收清单：两维核验字段与别名兼容

> **Spec 步骤**：T1。逐项绑定 E1 证据（代码行号 / 测试结果）。

## 1. 裁决项验收

| # | 验收项 | 证据 | 结论 |
|---|---|---|---|
| C-1 | Q3S1：source 新增 `existence_verified` 与 `content_verified` 两字段 | [research_evidence.py L124-142](../../researchclaw/pipeline/research_evidence.py#L124-L142)；[research_tools.py L266-281](../../researchclaw/agents/research_tools.py#L266-L281) | ✅ |
| C-2 | Q3S1：`verified` 保留为 `existence_verified` 别名，历史 payload 继续通过 | `_source_flag`（[L30-36](../../researchclaw/pipeline/research_evidence.py#L30-L36)）；`test_valid_evidence_is_accepted` 与 `test_content_verified_is_not_required_by_existence_check` | ✅ |
| C-3 | 存在性检查接受显式字段 | `test_source_accepts_explicit_existence_flag`（[L67](../../tests/test_p312_research_evidence.py#L67)） | ✅ |
| C-4 | 两字段皆缺时判红，且文案点名两字段 | `test_source_requires_existence_flag_when_alias_absent`（[L76](../../tests/test_p312_research_evidence.py#L76)）；[L50-54](../../researchclaw/pipeline/research_evidence.py#L50-L54) | ✅ |
| C-5 | `content_verified` 缺失**不**阻塞（S1 不设硬门） | `test_content_verified_is_not_required_by_existence_check`（[L83](../../tests/test_p312_research_evidence.py#L83)） | ✅ |
| C-6 | 元数据检索只置存在性，内容维恒 `False` | `test_claims_split_existence_and_content_flags`（[test_p313 L205-213](../../tests/test_p313_research_tools.py#L205-L213)） | ✅ |
| C-7 | R-3：语义写入 docstring，错误文案不再声称「已核验」 | [research_evidence.py L1-19](../../researchclaw/pipeline/research_evidence.py#L1-L19)；L50-54 | ✅ |
| C-8 | I-3：本批不产生任何 `content_verified: true` | 全仓 grep `content_verified` 仅两处写入且均为字面 `False` | ✅ |

## 2. 测试与回归

| 项 | 读数 |
|---|---|
| 定向 + 相关 | `test_p312_research_evidence.py` + `test_p313_research_tools.py` **41 passed** |
| 依赖 | 零新增第三方依赖 |
| payload 兼容 | 历史 `research_evidence.json`（仅 `verified`）不需迁移 |

## 3. 未覆盖与后续

| # | 事项 | 处置 |
|---|---|---|
| O-1 | `content_verified` 无写入方，恒 `False` | 属 S1 的有意边界；回原文核验（`fetch_url` + 文本匹配）留 S2 |
| O-2 | Q3S2 的「T1 方法学结论须 ≥1 content_verified」未实施 | 须待 O-1 就绪后另批；届时若直接加硬门会 strand 每个 run（DESIGN §4） |
| O-3 | 文档断言（论文/报告引用）尚未接入该两维字段 | 属 Q3S4 的适用范围，另批 |
| O-4 | 无守卫测试防止未来把 `content_verified` 默认设为 `True` | S2 批须补守卫，本批登记 |

## 4. 回退确认

删除 `_source_flag`、`_validate_source` 恢复读 `verified`、移除两处新增字段与 4 个新用例即可回退；`verified` 始终保留，故回退后新旧 payload 均可读。
