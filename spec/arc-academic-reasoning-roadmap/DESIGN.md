---
id: arc-academic-reasoning-roadmap-DESIGN
type: design
version: 1.5
status: in-review
date: 2026-12-04
depends: [arc-academic-reasoning-roadmap-RESEARCH]
upstream: arc-academic-reasoning-roadmap-RESEARCH
---

# 设计：学术推理规范补齐路线 P-272..P-275

## 1. 总原则

- 四个批次**独立实施、独立验收**；本文件只登记接口与边界。
- 外部规范是 reference 层，不是门禁；P-275 只做提示词与报告，不做硬失败。
- 所有新能力默认不改变既有 Stage 1–23 的成功语义，新增失败必须显式、
  可回滚、可关闭。

## 2. P-272 模拟评审 v2

| ID | 决策 |
|---|---|
| D-272-1 | 三个评审者各自独立调用：A 方法学、B 领域、C 统计/可复现 |
| D-272-2 | 每份评审输出 JSON：五项评分（soundness/novelty/reproducibility/statistics/clarity）、总分、recommendation、strengths/weaknesses、issues（id/severity/section/problem/required_action） |
| D-272-3 | 优先使用 `build_panel_llms` 的多模型；不足时复用 reviewer/生成模型，`independent` 如实记录 |
| D-272-4 | 产物：`stage-18/reviews/reviewer-{A,B,C}.json`、`review_panel.json`、聚合 `reviews.md`（保持 Stage 19 兼容） |
| D-272-5 | 聚合裁决：任一 reject → reject；任一 major → major_revision；其余取最高严重级 |

## 3. P-273 评审驱动闭环

| ID | 决策 |
|---|---|
| D-273-1 | 新增 `review_backflow`：把 issue 分类到 literature / hypothesis / experiment / analysis / paper |
| D-273-2 | 生成修订计划（点对点：issue → 目标 Stage → 动作），写 `revision_plan.json` |
| D-273-3 | 允许受控回退：论文类 → PAPER_OUTLINE；分析类 → RESULT_ANALYSIS；实验类 → EXPERIMENT_RUN；假设类 → HYPOTHESIS_GEN |
| D-273-4 | 每轮返修使用 `stage-19_vN` / `stage-18_vN` 版本目录；最多 2 轮 |
| D-273-5 | 收敛判据：无新增 major 且 major 数下降；未收敛则记录 `non_converged`，不无限循环 |

## 4. P-274 分支探索

| ID | 决策 |
|---|---|
| D-274-1 | 假设候选视为分支：`branches/<id>/` 保存假设、代码、运行与指标 |
| D-274-2 | 分支内复用 Stage 10–13，主流程只消费选定分支 |
| D-274-3 | 选择器按主指标、质量分、成本综合排序；支持人工指定 |
| D-274-4 | 默认关闭（`branches.enabled=false`），开启后受最大分支数与预算约束 |
| D-274-5 | 合并只复制胜者产物，不合并代码差异，避免多分支冲突 |

**实施（P-274）**：`branches.py` 提供假设解析、分支沙箱（硬链接复用 Stage 1–9 输入）、
指标读取、按主指标/质量/成本评分与胜者合并；只有到达 Stage 12 的分支可成为胜者，
否则回退到主路径。`runner.py` 在 Stage 10 前执行一次分支调度并跳过主流程 Stage 10–13；
`config.py` 新增 `branches.enabled/max_branches/budget_usd/manual_branch` 与三项权重。

## 5. P-275 推理约束落地

| ID | 决策 |
|---|---|
| D-275-1 | 论文草稿增加 claim-evidence 表：claim / 来源 ID / 定位 / 证据类型 |
| D-275-2 | 标注 exploratory 与 confirmatory；确证结论附样本量、口径、判定规则 |
| D-275-3 | 结论必须给出至少一个失效条件（反例义务） |
| D-275-4 | 统计块（估计量/样本/缺失处理/阈值）放在结果之前 |
| D-275-5 | 只产出警告与报告，不接硬门禁；引用核验仍由 Stage 23 负责 |
| D-275-6 | 从论文草稿提取 `paper_claims.jsonl`，与 Stage 9 ClaimRecord 建立映射；`[c-xxxx]` 必须解析到可交付声明，未知/未交付标记写报告 |
| D-275-7 | AR-01..08 复用于正文级 claim，输出 `paper_claim_report.json`；正文级仍只警告，硬失败归 P-278 |
| D-275-8 | 确证性正文 claim 必须引用统计块与样本量；探索性 claim 必须有 exploratory 标签 |

**实施（P-275）**：Stage 17 在草稿完成后写三份仅告警产物：
`paper_claims.jsonl`（claim-evidence 表行 + `[c-xxxxxxxx]` 命中）、
`reasoning_constraints_report.json`（缺表 RC-01、统计块未前置 RC-02、
确证缺统计 RC-03、缺反例 RC-04、缺标签 RC-05）、
`paper_claim_report.json`（未知标记 PC-01、未交付 PC-02、AR-01..08 逐条正文 claim）。
提示词统一追加 `REASONING_CONSTRAINTS_INSTRUCTION`；任何检查都不阻断阶段。

## 6. 非目标

- P-272、P-273、P-274、P-275 已实施。
- P-272 只改 Stage 18 评审路径；P-273 只加评审驱动的修订计划与受控回退，其余 Stage 1–23 实现不变。
- P-273 默认关闭（`review_backflow.enabled=false`），关闭时只写计划、不改变流程。
- P-274 默认关闭（`branches.enabled=false`），关闭时 Stage 10–13 行为与产物不变。
- P-275 只追加 Stage 17 告警报告与提示词约束，不接硬门禁；引用核验仍归 Stage 23。
