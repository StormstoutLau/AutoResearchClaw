---
id: arc-stage10-metric-contract-upstream-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-stage10-contract-preflight]
upstream: arc-master-roadmap
---

# 调研：Stage 10 metric 契约上游策略（B-38 M2）

> **状态**：P-331 完成立项调研并裁决 A（严格）；P-332 按 A 实施，DESIGN / IMPLEMENTATION / CHECKLIST 已补齐。
> **主文档**：[Stage 10 metric 契约上游策略调研](../../docs/arc-stage10-metric-contract-upstream-20261208.md)（含事实链、方案比较、社区对标与来源）。
> **批次**：P-331（T3 立项）+ P-332（T1 实施）。

## 1. 触发与问题

p327 在 entrypoint/probe/smoke 全过后，于 evidence 报 `metric_mismatch`（蓝图 `primary_metric` vs 入口 `condition`）。P-330（M1）已把 `METRIC_DEF` 的可解析性与名称一致性前移到写盘前，但未回答：

> **`primary_metric` 是否可以作为合格科研指标，还是必须要求上游产出真实 metric？**

## 2. 已核事实（本地）

| # | 事实 | 锚点 |
|---|---|---|
| L-1 | config 默认 `primary_metric`，无空值/标识符校验 | [config.py L719](../../researchclaw/config.py#L719)、[L1732](../../researchclaw/config.py#L1732) |
| L-2 | plan 缺 metrics 时静默回退 `["primary_metric"]` | [derive.py L521](../../researchclaw/plan/derive.py#L521) |
| L-3 | Stage 9 两条兜底分支写入 config metric key | [_experiment_design.py L381](../../researchclaw/pipeline/stage_impls/_experiment_design.py#L381)、[L401](../../researchclaw/pipeline/stage_impls/_experiment_design.py#L401) |
| L-4 | schema-deficit guard 只要求 baselines/methods/ablations，不含 metrics | [_experiment_design.py L436](../../researchclaw/pipeline/stage_impls/_experiment_design.py#L436) |
| L-5 | Stage 9 prompt 已要求 primary metric + direction | [ml.py L410](../../researchclaw/prompts/ml.py#L410) |
| L-6 | Stage 10 初始 metric = config key；蓝图存在后由 `resolve_metric` 优先 | [_code_generation.py L2528](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2528)、[L3228](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3228) |
| L-7 | 蓝图 YAML 示例不要求 `metric` 字段；找不到即回退 config | [shared.py L977](../../researchclaw/prompts/shared.py#L977)、[codegen_evidence.py L920](../../researchclaw/pipeline/codegen_evidence.py#L920) |
| L-8 | evidence 只比较归一化名称 | [codegen_evidence.py L942](../../researchclaw/pipeline/codegen_evidence.py#L942) |
| L-9 | M1 已拦截不可解析 `METRIC_DEF` | [stage10_preflight.py L53](../../researchclaw/pipeline/stage10_preflight.py#L53) |

### 2.3 调研档位

**S0 实施型**：上游 P-331 已完成 S2（13 条 T1 来源）并记录用户裁决 Q-1=A；本批只落地上游结论，不新增外部检索。证据出口：本节 + [P-331 主文档 §3.1](../../docs/arc-stage10-metric-contract-upstream-20261208.md#L95)。

### 2.4 逐方案支持审计（继承 P-331）

A 有 5 条 T1 直接支撑；B 无直接支撑；C 仅 opt-in 工程支撑。用户裁决 A 后，本批只实施 A，B/C 不进入代码。

### 2.5 标准工具复用检查（Step 0）

| 候选工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|---|---|---|---|
| pydantic | 高：项目未使用；为 1 个字段引入第二套配置体系，YAML→dataclass 路径需重写 | MIT，可离线 | 排除（体系不匹配） |
| jsonschema | 中：只能校验结构，不能判断“metric 是否真实” | MIT，可离线 | 排除（语义不覆盖） |
| pylint / pyright / ruff | 低：只能做静态规则 | 可离线 | 排除（本契约依赖 Stage 9 plan 语义） |
| jedi | 低 | 可离线 | 排除（签名/符号解析与本批无关） |
| 自研（stdlib `re` + `__post_init__` + guard） | 低：每处 5–10 行，复用现有路径 | 无新依赖 | **采用** |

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

## 7. Review（调研，独立 pass）

> `[自查·单视角]`（RULE-4）：P-331 文档完稿后独立复核；Q-1 已由用户裁决。

- [x] 13 条外部来源均标 T1 / 日期 / 版本，URL 可回源（2026-12-08 访问）
- [x] 本地 9 条锚点有文件与行号；P-332 实施后已更新漂移行号
- [x] A/B/C 支持分布有逐方案审计（主文档 §3.1）
- [x] 无未标注推测；“`primary_metric` 科研合格性”明确标为用户裁决
- [x] Q-1 裁决 A（严格）已记录；Q-2 仍显式待定
