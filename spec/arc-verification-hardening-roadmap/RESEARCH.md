---
id: arc-verification-hardening-roadmap-RESEARCH
type: design
version: 1.0
status: in-review
date: 2026-12-04
depends: [arc-stage10-variable-scoping-IMPLEMENTATION]
upstream: arc-stage10-variable-scoping-IMPLEMENTATION
---

# 调研：验证体系与运行治理的架构评审

## 1. 背景

P-257..P-280 的现场收口暴露出一类共同问题：门禁能力持续增加，但门禁本身的
可信度、成本上限和失败可解释性没有同步建设。本批把架构评审落成可执行批次，
只登记，不实施。

## 2. 评审问题与证据

| # | 问题 | 证据 |
|---|---|---|
| 1 | 缺少离线回放，门禁回归依赖小时级现场运行 | b19 用 8,524s 暴露签名漂移；b20 用 1.5h+ 暴露 scoping 误报 |
| 2 | 门禁无精度/召回度量，误报直接升 critical | b20 46→41 条 `UnboundLocalError` 假阳性；[code_agent.py](../../researchclaw/pipeline/code_agent.py#L2197-L2206) |
| 3 | 修复回路上下文与预算失控 | b20 `prompt_chars=106856`、响应 2,074 chars、`finish_reason=length`、`edits_requested=0` |
| 4 | 契约多头定义 | b19 blueprint / models.py / main.py / probe 四处 train 签名不一致 |
| 5 | 成本与时间无硬上限 | [cost_tracker.py](../../researchclaw/cost_tracker.py#L220-L222) 明示预算会 under-report |
| 6 | 可复现锚点不完整 | `code_version()` 只哈希两个生成器文件（[step_journal.py](../../researchclaw/pipeline/step_journal.py#L50-L97)） |
| 7 | 失败可观测性不足 | 定位 b19/b20 需交叉读日志、attempt、repair_trace、handoff |
| 8 | 生成代码隔离默认偏宽 | `network_policy: setup_only/full`（[config.py](../../researchclaw/config.py#L323)、[config.py](../../researchclaw/config.py#L351)） |
| 9 | 评审闭环缺位 | Stage 18 单次 LLM、无结构化 rubric；已登记 P-272/P-273 |
| 10 | 流程仪式成本高于现场止血速度 | P-280 单个 validator 修复需四文档 + digest + PR + CI |
| 11 | 门禁无注册表与顺序契约 | Stage 10 已叠加 compile/entrypoint/symbol/signature/scoping/alignment/probe 等多道门禁 |
| 12 | 模型能力画像缺失 | edit-protocol 与 whole-file 修复成功率无统计 |

## 3. 批次划分

| 批次 | 主题 | 覆盖问题 | 优先级 |
|---|---|---|---|
| P-281 | 门禁离线回放与失败语料库 | 1、7（回放侧） | P0 |
| P-282 | 门禁精度度量与影子模式 | 2 | P0 |
| P-283 | 阶段预算、进展判据与函数级修复 | 3、5 | P0 |
| P-284 | 契约注册表与门禁注册表 | 4、11 | P1 |
| P-285 | 可复现锚点与阶段判定产物 | 6、7 | P1 |
| P-286 | 生成代码隔离与修复协议画像 | 8、12 | P1 |

问题 9 继续由已登记的 P-272/P-273 承担；问题 10 作为流程约定写入 DESIGN §5，
不新增 P。

## 4. 非目标

- 本批不写实现代码，不改 Stage 1–23。
- 不替代 P-272/P-273 的评审闭环，不新增分支探索项（P-274 仍在队列）。
- 不改变现有门禁的默认 severity；P-282 先度量、后调整。

## 5. 验收（登记批）

| ID | 判据 |
|---|---|
| A-1 | P-281..P-286 在 PROGRESS 登记为 `planned` |
| A-2 | 四份文档齐全，明确未实施 |
| A-3 | 每批 5/5 session 与 digest 绑定 |
| A-4 | 登记批门禁全绿 |
