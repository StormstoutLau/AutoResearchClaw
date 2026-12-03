---
id: arc-academic-reasoning-roadmap-IMPLEMENTATION
type: design
version: 1.1
status: in-review
date: 2026-12-03
depends: [arc-academic-reasoning-roadmap-DESIGN]
upstream: arc-academic-reasoning-roadmap-DESIGN
---

# 实施计划：学术推理规范补齐路线（登记批，未实施）

> 本文件只登记计划，**没有代码改动、没有测试结果**。实施时各自另开批次。

## 1. P-272 模拟评审 v2

| 文件 | 计划内容 |
|---|---|
| `researchclaw/pipeline/review_service.py` | `ReviewerReport` / `ReviewPanelResult`；三角色独立调用；JSON 解析与聚合 |
| `researchclaw/pipeline/stage_impls/_review_publish.py` | Stage 18 写 `reviews/reviewer-{A,B,C}.json`、`review_panel.json`；`reviews.md` 保持兼容 |
| `tests/test_review_panel.py` | 三角色解析、聚合裁决、非法 JSON 降级 |

## 2. P-273 评审驱动闭环

| 文件 | 计划内容 |
|---|---|
| `researchclaw/pipeline/review_backflow.py`（新） | issue → 目标 Stage 分类；`revision_plan.json`；收敛判据 |
| `researchclaw/pipeline/runner.py` | 受控回退到 PAPER_OUTLINE / RESULT_ANALYSIS / EXPERIMENT_RUN / HYPOTHESIS_GEN |
| `tests/test_review_backflow.py` | 分类、回退上限、`vN` 目录、未收敛记录 |

## 3. P-274 分支探索

| 文件 | 计划内容 |
|---|---|
| `researchclaw/pipeline/branches.py`（新） | 分支注册表、状态、指标、选择器 |
| `researchclaw/pipeline/runner.py` | `branches.enabled` 时的分支调度与胜者合并 |
| `researchclaw/config.py` | 分支开关、最大分支数、预算 |
| `tests/test_branches.py` | 分支隔离、选择器、关闭时行为不变 |

## 4. P-275 推理约束落地

| 文件 | 计划内容 |
|---|---|
| `researchclaw/prompts/*.py` | claim-evidence 表、探索/确证标签、反例、统计块 |
| `researchclaw/pipeline/stage_impls/_paper_writing.py` | 生成 `reasoning_constraints_report.json`，只报警告 |
| `researchclaw/evidence/paper_claims.py`（新） | 从草稿提取正文断言、`[c-xxxx]` 映射、AR-01..08 复用、`paper_claims.jsonl` |
| `researchclaw/evidence/claim_spine.py` | 导出/校验正文 claim 标记与 `paper_claim_report.json` |
| `tests/test_reasoning_constraints.py` | 缺表/缺标签/缺反例时产生警告 |
| `tests/test_paper_claims.py` | 未知标记、未交付声明、确证性统计块缺失的警告 |

## 5. 边界

- 四个批次均未开始，PROGRESS 状态为 `planned`。
- 本批只保证登记文档与 session 通过门禁。
