---
id: arc-stage10-contract-preflight-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-call-site-missing-arguments, arc-entrypoint-rejection-feedback]
upstream: arc-master-roadmap
---

# 调研：Stage 10 写盘前契约预检与修复事务化（B-38）

> **状态**：P-329 完成立项调研（零代码）；P-330 落地 M1，DESIGN / IMPLEMENTATION / CHECKLIST 已补齐。
> **主文档**：[Stage 10 契约预检与修复事务化调研](../../docs/arc-stage10-contract-preflight-20261208.md)（含失败链、社区对标、来源清单）。
> **批次**：P-329（T3，Layer-0，零代码 / 零门禁变更）。

## 1. 触发与问题

p323 → p327 两次 B 站 Stage 10 运行连续失败，且每次修复后失败点向下游迁移：

- p323：入口缺参，probe 层 `hard_fail`；P-326/P-327 修复后；
- p327：entrypoint / probe / smoke 全过，evidence 层 `metric_mismatch` 失败，3853 s。

问题：**为什么修复似乎无法结束，以及是否应把 evidence 层的静态约束前移为统一契约。**

## 2. 已核事实（本地）

| # | 事实 | 锚点 |
|---|---|---|
| L-1 | evidence 失败直接 FAILED，不进入修复 | [_code_generation.py L4730](../../researchclaw/pipeline/stage_impls/_code_generation.py#L4730) |
| L-2 | evidence 汇总声明文件、符号、metric 名称/数值 | [codegen_evidence.py L1104](../../researchclaw/pipeline/codegen_evidence.py#L1104) |
| L-3 | metric 一致性只在 evidence 检查 | [codegen_evidence.py L942](../../researchclaw/pipeline/codegen_evidence.py#L942) |
| L-4 | 入口基础契约只检查 `METRIC_DEF` 是否存在 | [entrypoint_contract.py L98](../../researchclaw/pipeline/entrypoint_contract.py#L98) |
| L-5 | metric 默认占位符 | [config.py L719](../../researchclaw/config.py#L719) |
| L-6 | experiment plan 缺 metrics 时静默回退 | [derive.py L521](../../researchclaw/plan/derive.py#L521) |
| L-7 | 修复循环分散：主修复 / per-file / 符号 / 入口 / probe，各有预算 | 主文档 §2.2 |

## 3. 已核事实（外部）

社区没有与 ARC Stage 10 同构的公开系统，但以下模式有强支撑：

- **shift-left / contract-first**：Microsoft AGT 的分层 shift-left governance；OpenAPI schema-first；Pact 消费者驱动契约。
- **外部验证器反馈**：Huang et al. 指出无外部反馈的自纠不可靠；CRITIC 与 error-location 研究表明“给定错误位置”后修正更有效。
- **evaluator-optimizer**：Anthropic agent 指南把生成 + 评估反馈作为独立工作流；Claude Agent SDK 明确建议规则化反馈并说明失败原因。
- **编译/执行反馈**：ReChisel 用编译/仿真反馈并加入 escape mechanism；SWE-agent 用 ACI 与执行反馈。
- **结构化输出**：OpenAI strict schema 可消除格式错误，但只约束形状，不保证内容语义。

完整来源 14 条见主文档 §6。

**档位**：S2（探索/方案比较）；外部来源 14 条，其中 ≥5 条一手文档/论文，满足 S2 门槛。

## 4. 结论与分级

| 级别 | 内容 |
|---|---|
| M1（P0） | 统一写盘前契约预检：语法、导入、调用点、入口 guard、精确 `METRIC_DEF`、声明文件、符号契约、compute 标记；候选写盘前与每轮修复后各跑一次，问题一次性回灌 |
| M2（P1） | metric 契约上游策略：要求真实 metric 或明确 `primary_metric` 为规范 key；入口名称必须可解析 |
| M3（P1） | 修复事务化：修复后重跑全套 preflight、记录 issue 集合与 digest、无进展提前回逃逸 |

**非目标**：单个巨型门禁函数；LLM-as-judge 硬门禁；改变 evidence 失败语义；承诺提高生成质量。

## 5. 边界与开放问题

- 本批零代码、零门禁变更；不部署 B 站、不重跑。
- `primary_metric` 是否可接受属产品/科研语义裁决，M2 处理。
- 哪些 evidence 检查可静态前移，M1 先覆盖低风险项，数值契约仍留 evidence。
- 修复事务的回滚粒度（按文件 / 整组）留 M3 设计。

## 6. 立项验收

| ID | 判据 |
|---|---|
| R-1 | 失败链（p323/p327）有现场产物与代码锚点 |
| R-2 | 三层门禁覆盖面差与修复循环分裂有对照表 |
| R-3 | 社区对标区分强/中/无支撑，来源可点开 |
| R-4 | B-38 拆为 M1/M2/M3，每级有可测量验收 |
| R-5 | 明确非目标与零代码边界 |

## 7. M1 实施补充（P-330）

P-329 的 §4 M1 表项由 P-330 落地，本节只登记实施时确认的边界，不改动前文取证。

| ID | 确认项 |
|---|---|
| M1-1 | 新增单一 `validate_stage10_candidate(files, blueprint, metric, exp_dir=None)`，返回带稳定错误码的 `PreflightIssue` 列表；覆盖语法、导入、调用点（过多/未知 kwarg/缺参）、入口 guard、精确 `METRIC_DEF`、声明文件、符号契约、compute 标记 |
| M1-2 | `entrypoint_contract.entrypoint_issue_details` 成为入口基础契约的结构化单一来源，`entrypoint_issues` 保持原字符串行为 |
| M1-3 | 写盘前复用 `introduced_preflight_issues` 做增量拦截（P-234 语义不变）；新增覆盖项为声明文件、签名漂移、入口调用与蓝图不一致、`METRIC_DEF` 不可解析、compute 标记 |
| M1-4 | 修复轮结束后统一复检一次，写 `stage-10/preflight.json` 并记录 `repair_trace` 的 `preflight` 事件，便于统计拦截率；不改变 evidence 硬失败语义 |
| M1-5 | 入口合成模板改为字面量 `METRIC_DEF`，使确定性兜底也能被统一预检与 evidence 解析 |

**非目标维持**：不做单个巨型门禁、不引入 LLM-as-judge 硬门禁、不做运行时/数值检查、不改变 evidence 失败策略。M2（metric 上游策略）与 M3（修复事务化/无进展逃逸）仍待立项实施。
