---
id: arc-academic-reasoning-roadmap-IMPLEMENTATION
type: design
version: 1.5
status: in-review
date: 2026-12-04
depends: [arc-academic-reasoning-roadmap-DESIGN]
upstream: arc-academic-reasoning-roadmap-DESIGN
---

# 实施计划：学术推理规范补齐路线（P-272..P-275 已实施）

> P-272..P-275 已实施并收口。

## 1. P-272 模拟评审 v2

| 文件 | 计划内容 |
|---|---|
| `researchclaw/pipeline/review_service.py` | `ReviewerReport` / `ReviewPanelResult`；三角色独立调用；JSON 解析与聚合 |
| `researchclaw/pipeline/stage_impls/_review_publish.py` | Stage 18 写 `reviews/reviewer-{A,B,C}.json`、`review_panel.json`；`reviews.md` 保持兼容 |
| `tests/test_review_panel.py` | 三角色解析、聚合裁决、非法 JSON 降级 |

**实施（P-272）**：`run_review_panel` 按 A 方法学 / B 领域 / C 统计独立调用，
每份输出五项评分、overall、recommendation、strengths/weaknesses 与逐条 issue；
`aggregate_recommendation` 实现 reject > major_revision > minor_revision > accept；
Stage 18 优先使用 `build_panel_llms`，缺失时复用 reviewer/generator 并如实记录
`independent`；产物为 `stage-18/reviews/reviewer-{A,B,C}.json`、`review_panel.json`
与聚合 `reviews.md`；定向 19 tests passed。

## 2. P-273 评审驱动闭环

| 文件 | 计划内容 |
|---|---|
| `researchclaw/pipeline/review_backflow.py`（新） | issue → 目标 Stage 分类；`revision_plan.json`；收敛判据 |
| `researchclaw/pipeline/runner.py` | 受控回退到 PAPER_OUTLINE / RESULT_ANALYSIS / EXPERIMENT_RUN / HYPOTHESIS_GEN |
| `tests/test_review_backflow.py` | 分类、回退上限、`vN` 目录、未收敛记录 |

**实施（P-273）**：新增 `review_backflow.py`，把 issue 分类为 literature /
hypothesis / experiment / analysis / paper，生成点对点 `revision_plan.json`；
受控回退仅允许 hypothesis/experiment/analysis/paper 四类，目标为 8/12/14/16；
`runner.py` 在 Stage 18 完成后计算计划，启用 `review_backflow.enabled` 时按
`stage-18_vN` / `stage-19_vN` 快照并回退；收敛判据为“无新增 major 且 major
数下降”，最多 2 轮，未收敛写 `non_converged` 并继续后续阶段；Stage 19 把
计划注入修订提示词并落盘 `stage-19/revision_plan.json`。定向 18 tests passed。

## 3. P-274 分支探索

| 文件 | 计划内容 |
|---|---|
| `researchclaw/pipeline/branches.py`（新） | 分支注册表、状态、指标、选择器 |
| `researchclaw/pipeline/runner.py` | `branches.enabled` 时的分支调度与胜者合并 |
| `researchclaw/config.py` | 分支开关、最大分支数、预算 |
| `tests/test_branches.py` | 分支隔离、选择器、关闭时行为不变 |

**实施（P-274）**：新增 `branches.py`：从 `stage-08/hypotheses.md` 解析候选（`## H1`
等标题，最多 `max_branches` 个）；每个分支在 `branches/<id>/` 中以硬链接复制 Stage 1–9
输入并注入单一假设，复用 `execute_stage` 运行 Stage 10–13；从分支自己的
`stage-12/runs/results.json` 读取指标，按主指标（方向感知）、质量分（完成阶段比例）
与成本加权评分，支持 `manual_branch` 指定；只有到达 Stage 12 的分支可胜出，胜者
产物复制回主运行目录，失败则回退主路径。`runner.py` 在 Stage 10 前执行一次调度并
跳过主流程 Stage 10–13；`config.py` 新增 `branches` 配置项。默认关闭时零行为变化。
定向 9 tests passed，相关回归 84 passed（含 runner 46 passed）。

## 4. P-275 推理约束落地

| 文件 | 计划内容 |
|---|---|
| `researchclaw/prompts/*.py` | claim-evidence 表、探索/确证标签、反例、统计块 |
| `researchclaw/pipeline/stage_impls/_paper_writing.py` | 生成 `reasoning_constraints_report.json`，只报警告 |
| `researchclaw/evidence/paper_claims.py`（新） | 从草稿提取正文断言、`[c-xxxx]` 映射、AR-01..08 复用、`paper_claims.jsonl` |
| `researchclaw/evidence/claim_spine.py` | 导出/校验正文 claim 标记与 `paper_claim_report.json` |
| `tests/test_reasoning_constraints.py` | 缺表/缺标签/缺反例时产生警告 |
| `tests/test_paper_claims.py` | 未知标记、未交付声明、确证性统计块缺失的警告 |

**实施（P-275）**：新增 `researchclaw/evidence/paper_claims.py`：解析 claim-evidence
表与 `[c-xxxxxxxx]` 标记，生成 `paper_claims.jsonl`；`build_reasoning_constraints_report`
输出 RC-01..05（缺表、统计块未前置、确证缺统计、缺反例、缺标签）；
`build_paper_claim_report` 解析 Stage 9 ClaimRecord（未知 PC-01、不可交付 PC-02），
并复用 AR-01..08 对正文 claim 逐条检查；Stage 17 在草稿完成后写三份告警产物，
失败只记 warning；提示词经 `prompts/shared.py` 的 `REASONING_CONSTRAINTS_INSTRUCTION`
统一追加 claim 表、探索/确证标签、反例与统计块要求。定向 10 tests passed，
相关回归 124 + 92 passed。`claim_spine.py` 无需改动（既有标记抽取与导出复用）。

## 5. 边界

- P-272、P-273、P-274、P-275 已实施并收口（PROGRESS `done`）。
- P-272 仅改 Stage 18 评审路径；P-273 仅在显式开启 `review_backflow.enabled` 时改变流程。
- 关闭 P-273 时仍生成 `revision_plan.json` 供 Stage 19 使用，但不回退、不写 `revision_history.json`。
- P-273 最多 2 轮；未收敛记录 `non_converged` 后继续 Stage 19，不无限循环。
- P-274 仅在显式开启 `branches.enabled` 时改变流程；无分支到达 Stage 12 时回退主路径。
- P-274 分支目录只保存 Stage 10–13 与指标，合并只复制胜者产物，不合并代码差异。
- P-275 只写 Stage 17 告警报告与提示词约束，不改变任何阶段成功语义；引用核验仍由 Stage 23 负责。
- 无 LLM 时仍产出三份 `parse_error` 报告与 `review_panel.json`，不把评审缺失升级为阶段失败。
- 其余批次的边界见各批设计；本 spec 只保证登记文档与 session 通过门禁。
