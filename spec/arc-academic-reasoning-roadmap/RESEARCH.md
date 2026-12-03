---
id: arc-academic-reasoning-roadmap-RESEARCH
type: design
version: 1.1
status: in-review
date: 2026-12-03
depends: [arc-stage10-entrypoint-execution-probe-IMPLEMENTATION]
upstream: arc-stage10-entrypoint-execution-probe-IMPLEMENTATION
---

# 调研：学术推理规范差距与 P-272..P-275 登记

## 1. 背景

对照外部规范 `F:\Spec_Workflow\spec\academic-writing-workflow`（八条推理约束 +
九步工作流 + 回溯/分支/评审闭环），核查 ARC 当前实现。本批只做**立项登记**，
不实施任何 P-272..P-275 的代码。

## 2. 八条约束对照

| # | 约束 | ARC 现状 | 判定 |
|---|---|---|---|
| 1 | 主张—证据绑定 | `ASSERTION_EVIDENCE_FRAMEWORK`、Stage 23 引用核验、Review 提示词要求 claim 对齐 | 部分 |
| 2 | 区分探索与确证 | 假设要求 falsifiable，但无 exploratory/confirmatory 标签与预注册 | 缺失 |
| 3 | 禁止“研究表明” | 论文/评审提示词与引用核验 | 部分 |
| 4 | 统计口径前置 | 提示词要求 p 值/CI/n>1，无结构化统计块 | 部分 |
| 5 | 反例义务 | 假设有 failure condition，论文结论未强制 | 部分 |
| 6 | 多模型共识只作过滤 | 有 reviewer/debate/tournament，但无显式约束 | 部分 |
| 7 | 形式化优先 | 无定义/命题/反例结构要求 | 缺失 |
| 8 | 执行面隔离 | 事件流、checkpoint、run 目录 | 满足 |

## 3. 评审与闭环现状

| 事实 | 证据 |
|---|---|
| Stage 18 有模拟评审：单次 LLM 调用，提示词要求 Reviewer A/B/C 三个视角 | [ml.py](../../researchclaw/prompts/ml.py#L1095-L1125) |
| 独立 reviewer 是可选配置；未配置时作者模型自审 | [llm/__init__.py](../../researchclaw/llm/__init__.py#L98-L112) |
| 评审输出为 markdown，无结构化评分/建议/issue 编号 | [review_service.py](../../researchclaw/pipeline/review_service.py#L177-L204) |
| Stage 19 只修订一次，无复审；Stage 20 拒绝只回 PAPER_OUTLINE | [stages.py](../../researchclaw/pipeline/stages.py#L118-L123) |

## 4. 分支与探索现状

| 事实 | 证据 |
|---|---|
| 假设生成有 best-of-N tournament / 多模型 debate | [\_synthesis.py](../../researchclaw/pipeline/stage_impls/_synthesis.py#L143-L221) |
| Stage 15 支持 PROCEED/PIVOT/REFINE，PIVOT 回到假设、REFINE 回到精炼，最多 2 次 | [stages.py](../../researchclaw/pipeline/stages.py#L129-L134) |
| CodeAgent 有 solution tree search，但默认关闭且只探索代码候选 | [config.py](../../researchclaw/config.py#L498-L501) |
| 无 DAG/并行分支运行、分支注册表、分支对比与合并 | 代码检索无对应模块 |

## 5. 四个登记批次

| 批次 | 主题 | 目标 |
|---|---|---|
| P-272 | 模拟评审 v2 | 三个独立评审调用 + 结构化 rubric + 逐条 issue |
| P-273 | 评审驱动闭环 | 评审 issue → 目标 Stage 的修订计划 + 受控回退 + vN 轮次 |
| P-274 | 分支探索 | 假设分支独立运行、对比、选择与合并 |
| P-275 | 推理约束落地 | claim-evidence 表、探索/确证标签、反例、统计块 |

## 6. v1.1 升级：正文断言接线（2026-12-04）

| 事实 | 证据 |
|---|---|
| Stage 9 已生成假设级 ClaimRecord，Stage 20/23 已接线 AR-01..08 | [stage_hooks.py](../../researchclaw/evidence/stage_hooks.py#L59-L195) |
| 论文只用 `[c-xxxx]` 标记做 trace，未校验段落语义 | [claim_spine.py](../../researchclaw/evidence/claim_spine.py#L403-L432) |
| 正文断言未提取为 ClaimRecord，AR 检查覆盖不到论文表述 | 代码检索无 `paper_claims` 模块 |

升级范围：D-275-6..8，仍只警告、不接硬门禁；硬门禁由 P-278 负责。

## 7. 非目标

- 本批不写任何实现代码，不改 Stage 18/19/20。
- 不把外部规范接入门禁（规范本身声明“不是门禁”）。

## 8. 验收（登记批）

| ID | 判据 |
|---|---|
| A-1 | 四个批次均在 PROGRESS 登记为 `planned` |
| A-2 | 每批四个文档齐全，明确“未实施” |
| A-3 | 每批有 5/5 session 与 digest 绑定 |
| A-4 | 登记批门禁全绿 |
