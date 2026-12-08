---
id: arc-stage10-metric-contract-upstream-RESEARCH
type: design
version: 0.1
status: draft
date: 2026-12-08
depends: [arc-stage10-contract-preflight]
upstream: arc-master-roadmap
---

# 调研（草案）：Stage 10 metric 契约上游策略（B-38 M2）

> **状态**：仅立项登记。DESIGN / IMPLEMENTATION / CHECKLIST 待实施时补齐。
> **主文档**：[Stage 10 metric 契约上游策略调研](../../docs/arc-stage10-metric-contract-upstream-20261208.md)（含事实链、方案比较、社区对标与来源）。
> **批次**：P-331（T3，Layer-0，零代码 / 零门禁变更）。

## 1. 触发与问题

p327 在 entrypoint/probe/smoke 全过后，于 evidence 报 `metric_mismatch`（蓝图 `primary_metric` vs 入口 `condition`）。P-330（M1）已把 `METRIC_DEF` 的可解析性与名称一致性前移到写盘前，但未回答：

> **`primary_metric` 是否可以作为合格科研指标，还是必须要求上游产出真实 metric？**

## 2. 已核事实（本地）

| # | 事实 | 锚点 |
|---|---|---|
| L-1 | config 默认 `primary_metric`，无空值/标识符校验 | [config.py L719](../../researchclaw/config.py#L719)、[L1732](../../researchclaw/config.py#L1732) |
| L-2 | plan 缺 metrics 时静默回退 `["primary_metric"]` | [derive.py L521](../../researchclaw/plan/derive.py#L521) |
| L-3 | Stage 9 两条兜底分支写入 config metric key | [_experiment_design.py L381](../../researchclaw/pipeline/stage_impls/_experiment_design.py#L381)、[L401](../../researchclaw/pipeline/stage_impls/_experiment_design.py#L401) |
| L-4 | schema-deficit guard 只要求 baselines/methods/ablations，不含 metrics | [_experiment_design.py L412](../../researchclaw/pipeline/stage_impls/_experiment_design.py#L412) |
| L-5 | Stage 9 prompt 已要求 primary metric + direction | [ml.py L410](../../researchclaw/prompts/ml.py#L410) |
| L-6 | Stage 10 初始 metric = config key；蓝图存在后由 `resolve_metric` 优先 | [_code_generation.py L2486](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2486)、[L3175](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3175) |
| L-7 | 蓝图 YAML 示例不要求 `metric` 字段；找不到即回退 config | [shared.py L969](../../researchclaw/prompts/shared.py#L969)、[codegen_evidence.py L920](../../researchclaw/pipeline/codegen_evidence.py#L920) |
| L-8 | evidence 只比较归一化名称 | [codegen_evidence.py L942](../../researchclaw/pipeline/codegen_evidence.py#L942) |
| L-9 | M1 已拦截不可解析 `METRIC_DEF` | [stage10_preflight.py L53](../../researchclaw/pipeline/stage10_preflight.py#L53) |

## 3. 已核事实（外部）

- **配置债与 fail-fast**：ML 系统的配置常被当作事后补充，配置错误是主要技术债来源（Sculley et al., NeurIPS 2015 §6）；ML Test Score 将配置/数据测试纳入生产就绪（Breck et al., 2017）；Data Validation for ML 主张在输入边界校验（Breck et al., SysML 2019）。
- **指标必须有定义**：HuggingFace Evaluate 为每个 metric 附带 documentation card（描述、范围、限制）；MLPerf 为每个基准固定 quality metric 与规则；NeurIPS Paper Checklist 要求实验说明指标与设置。
- **名称必须稳定可映射**：Evaluation Cards 明确把名称变体映射到稳定标识；Model Cards 要求报告可比较的评测结果。
- **结构校验 ≠ 语义校验**：JSON Schema 规范只断言结构；Pydantic 在启动期拒绝非法配置但不会判断业务语义。
- **默认关闭、显式开启**：Saltzer & Schroeder 的 fail-safe defaults 主张默认拒绝、显式授权；Kubernetes feature gates 对 Alpha 特性默认关闭并要求显式开启。

完整来源 13 条、均为 T1，见主文档 §6。

**逐方案支持分布**：A 有 5 条 T1 直接支撑；B 无直接支撑，且指标定义类来源反而要求真实指标；C 的默认分支继承 A，opt-in 分支仅由 fail-safe defaults / feature gates 支撑，属工程折中。详见主文档 §3.1。

**档位**：S2（探索/方案比较）；外部来源 13 条且 ≥1 条 T1，满足 S2 门槛。

## 4. 方案与推荐

| 级别 | 内容 |
|---|---|
| A（严格） | 要求真实 metric：config 校验 + Stage 9 metrics 必填 + 蓝图声明 metric；缺失即 fail-fast/PAUSED |
| B（兼容） | 仅作显式 opt-in 的降级逃生口：`primary_metric` 必须有固定计算方式与文档定义，禁止自由文本/语义为空 |
| C（不采用） | 默认 A；`primary_metric` 仅在显式 opt-in 时按 B 处理；属工程折中，未被用户裁决采用 |

**用户裁决（2026-12-08）：Q-1 选 A（严格）**。M2 按 A 实施——config 校验 + Stage 9 metrics 必填 + 蓝图声明 metric，缺失即 fail-fast/PAUSED；B/C 不纳入本批实施，仅保留为分析记录。入口可解析性沿用 M1，不重复实现。

**非目标**：不做单个巨型门禁；不改 evidence 数值契约；不承诺指标科研质量；不并入 M3 修复事务化。

## 5. 边界与开放问题

- 本批零代码、零门禁变更；不部署 B 站、不重跑。
- Q-1：**已裁决（2026-12-08）：A（严格）**；`primary_metric` 不作为放行路径，B/C 不纳入实施。
- Q-2：metric direction（higher/lower）是否纳入 M2 强制项——本批只登记事实链 F-4，实施时再裁决。
- 旧配置/旧 run 的兼容路径与 A 的失败提示形态，留 DESIGN；不提供通用指标 opt-in 开关。

## 6. 立项验收

| ID | 判据 |
|---|---|
| R-1 | p327 的占位符链条有逐跳代码锚点（config → plan → 蓝图 → evidence） |
| R-2 | A/B/C 三方案在语义、迁移成本、误杀风险、可观测性上可比较 |
| R-3 | 社区对标区分强/中/无支撑，来源可点开且标 Layer/日期/版本 |
| R-4 | M2 验收 A-1..A-7 可离线测量，且与 M1 边界不重叠 |
| R-5 | 明确非目标、零代码边界与待裁决的 Q-1/Q-2 |
