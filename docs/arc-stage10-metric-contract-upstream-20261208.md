# Stage 10 metric 契约上游策略调研（B-38 M2 立项，2026-12-08）

> **性质**：Layer-0 调研（**B-38 M2 立项依据**），零代码 / 零门禁变更。只做本地取证、方案比较与社区对标，不构成实施承诺。
> **触发**：p327 在 entrypoint/probe/smoke 全过后，于 evidence 报 `metric_mismatch`：蓝图 metric `primary_metric`，入口实际输出 `condition`；名称不一致背后是“指标语义为空”的上游占位符。M1（P-330）已把**可解析性与名称一致性**前移，但没有回答“`primary_metric` 是否可以作为合格指标”。
> **取证环境**：本地仓 `main@30560b4`（P-330 已合并），源码与测试为 E1；社区资料为 E3，访问 2026-12-08。
> **边界**：① 不裁决具体科研主题应使用哪个指标；② 不评估模型生成的指标质量；③ 不改 evidence 数值契约（`metric_contract.py`）；④ 本文不含代码改动。

---

## 0. 结论摘要

1. **占位符是“合法默认值”，不是异常**：`config.experiment.metric_key` 默认 `primary_metric`（[config.py L719](../researchclaw/config.py#L719)、解析 [L1732](../researchclaw/config.py#L1732)）；Stage 9 在 plan 缺 metrics 时静默回退 `["primary_metric"]`（[derive.py L521](../researchclaw/plan/derive.py#L521)），两条 Stage 9 兜底分支也写入 `[config.experiment.metric_key, "secondary_metric"]`（[_experiment_design.py L381](../researchclaw/pipeline/stage_impls/_experiment_design.py#L381)、[L401](../researchclaw/pipeline/stage_impls/_experiment_design.py#L401)）。
2. **Stage 9 的“内容缺失暂停”不覆盖 metrics**：schema-deficit guard 只要求 `baselines/proposed_methods/ablations`（[_experiment_design.py L412](../researchclaw/pipeline/stage_impls/_experiment_design.py#L412)），所以“没有指标”的 plan 可以继续进入 Stage 10。
3. **蓝图格式没有 metric 字段的硬性要求**：架构提示只给 `PRIMARY METRIC: {metric}`（[shared.py L939](../researchclaw/prompts/shared.py#L939)），YAML 示例未声明 `metric`（[shared.py L969](../researchclaw/prompts/shared.py#L969)）；`blueprint_metric()` 递归找 `primary_metric|metric|metric_name`，找不到就由 `resolve_metric()` 回退到 config（[codegen_evidence.py L920](../researchclaw/pipeline/codegen_evidence.py#L920)、[L927](../researchclaw/pipeline/codegen_evidence.py#L927)）。
4. **最终门禁只比较名称**：`check_metric_consistency()` 归一化后比较蓝图与 `METRIC_DEF` 名称（[codegen_evidence.py L942](../researchclaw/pipeline/codegen_evidence.py#L942)）。名称一致即可通过，语义为空不会被发现；M1 新增的 `entrypoint_metric_unparseable`（[stage10_preflight.py L53](../researchclaw/pipeline/stage10_preflight.py#L53)）只补“不可解析”，仍不判语义。
5. **M2 的问题是策略选择，不是再加一条检查**：A 强制真实指标（缺则 fail-fast）；B 允许 `primary_metric` 作为规范 key；C 混合（默认 A，显式 opt-in 才走 B）。**逐方案外部支持审计**：A 有 5 条 T1 直接支撑；B 无直接支撑，且“指标必须有定义”类来源（metric card、MLPerf）反而要求真实指标；C 的默认分支继承 A，opt-in 分支仅有 fail-safe defaults / feature gate 类工程支撑，属于**工程折中**，没有“混合优于 A”的实证结论。“`primary_metric` 是否科研合格”仍须产品/科研裁决。

**用户裁决（2026-12-08）：Q-1 选 A（严格）**。M2 按 A 实施——config/plan/蓝图任一缺失即 fail-fast/PAUSED，要求真实 metric；`primary_metric` 不再作为通用指标放行，B/C 的 opt-in 逃生口不纳入本批实施，仅保留为分析记录。

---

## 1. 事实链（本地 E1）

### 1.1 一次失败的完整路径

| 跳 | 事实 | 锚点 |
|---|---|---|
| 1 | config 默认 `primary_metric`，无空值/标识符校验 | [config.py L719](../researchclaw/config.py#L719)、[L1732](../researchclaw/config.py#L1732) |
| 2 | Stage 9 prompt 已要求 `metrics` 里写 primary metric + direction | [ml.py L410](../researchclaw/prompts/ml.py#L410) |
| 3 | 模型仍可能漏掉 metrics；判别 guard 不含 metrics，plan 继续 | [_experiment_design.py L412](../researchclaw/pipeline/stage_impls/_experiment_design.py#L412) |
| 4 | plan 图构建时静默补 `primary_metric` / `primary_dataset` / `baseline` | [derive.py L521](../researchclaw/plan/derive.py#L521) |
| 5 | Stage 10 初始 metric = config key；蓝图存在后 `resolve_metric` 让蓝图优先 | [_code_generation.py L2486](../researchclaw/pipeline/stage_impls/_code_generation.py#L2486)、[L3175](../researchclaw/pipeline/stage_impls/_code_generation.py#L3175) |
| 6 | 蓝图 YAML 示例无 `metric` 字段要求；`blueprint_metric` 找不到即回退 | [shared.py L969](../researchclaw/prompts/shared.py#L969)、[codegen_evidence.py L920](../researchclaw/pipeline/codegen_evidence.py#L920) |
| 7 | 入口 `METRIC_DEF` 只做名称归一化比较 | [codegen_evidence.py L942](../researchclaw/pipeline/codegen_evidence.py#L942) |
| 8 | `experiment_spec.md` 把解析后的 metric 原样写成 “Primary metric key” | [_code_generation.py L4211](../researchclaw/pipeline/stage_impls/_code_generation.py#L4211) |

### 1.2 四种可复现的失败形态

| ID | 形态 | 触发 | 后果 |
|---|---|---|---|
| F-1 | 静默占位符 | plan 缺 metrics，config 保持默认 | 名称一致、语义为空，evidence 通过 |
| F-2 | 自由文本扩写 | 模型把 `primary_metric` 扩成 `condition monitor seed ...` | P-328/M1 可拦名称不一致或不可解析 |
| F-3 | 非规范 key | config 写入空串、空格、标点 | 生成端与 evidence 都按字面名比较，产物不可解析或不可复现 |
| F-4 | 方向漂移 | config `metric_direction` 默认 `minimize`，但科研指标常为 higher | Stage 9 prompt 约束 direction，运行值契约另有检查；本批只登记 |

### 1.3 已有但不充分的防线

| 防线 | 已覆盖 | 仍缺口 |
|---|---|---|
| P-328 / M1 写盘前 | `METRIC_DEF` 存在、可解析、与蓝图名称一致 | 蓝图 metric 本身是否真实 |
| evidence 名称门 | 归一化名称相等 | 语义、来源、方向 |
| `metric_contract.py` | 运行值有限、非 fallback 零值、样本数、条件数 | 属 Stage 12 数值契约，不解决上游 key 为空 |

---

## 2. 方案比较

| 维度 | A 强制真实指标 | B 规范占位 key | C 混合（推荐） |
|---|---|---|---|
| 触发条件 | config/plan/蓝图任一缺失即 fail-fast | 允许 `primary_metric` 作为规范通用 key | 默认 A；显式 opt-in 才允许 B |
| 科研语义 | 强：指标来自 plan 的真实 endpoint | 弱：仅作降级逃生口；必须固定计算方式并文档化，不能语义为空 | 默认强，例外可审计 |
| 外部支持 | 强：5 条 T1 直接支撑（S-1/S-2/S-3/S-10/S-11） | 无直接支撑；S-4/S-5/S-6 要求真实指标 | 默认分支继承 A；opt-in 由 S-12/S-13 支撑，仅工程折中 |
| 迁移成本 | 中：旧配置与不合格 plan 会被暂停 | 低：保持现状 | 中低：默认路径收紧，显式开关保留兼容 |
| 误杀风险 | 中：某些探索型主题可能确实只有通用指标 | 低 | 可控：opt-in + 决策记录 |
| 可观测性 | 需要 `metric_source` 记录 | 简单 | 统一 `metric_source` ∈ {config, plan, blueprint, placeholder} |
| 与 M1 衔接 | 入口可解析性已由 M1 保证 | 同左 | 同左 |

**不采用 D**（只保留名称比较）：这正是 p327 的现状，无法阻止“名称一致但语义为空”。

**用户裁决（2026-12-08）**：选择 **A（严格）**；B/C 保留为分析记录，不纳入 M2 实施。

### 2.1 A 的实施关键点（用户裁决后）

1. **config 边界校验**：`metric_key` 必须非空、可归一化为标识符；空串/纯空白/自由文本在加载时拒绝，并给出字段路径。
2. **Stage 9 内容 guard 纳入 metrics**：缺 `metrics` 时 PAUSED 并给出修复提示；`derive` 的 `["primary_metric"]` 兜底删除。
3. **蓝图必须声明 metric（禁止回退）**：`architecture_planning` 的 YAML 契约增加 `metric`；`resolve_metric` 不再回退到 config/placeholder，缺失即报错并指向补齐路径。
4. **`primary_metric` 不作为放行路径**：若 config 默认值未被 plan/蓝图真实指标覆盖，按缺失处理；不提供通用指标 opt-in 开关（B/C 不纳入本批实施）。
5. **入口可解析性沿用 M1**：`METRIC_DEF` 不可解析已在写盘前拦截，M2 不重复实现。

---

## 3. 社区对标

| 本方案要素 | 社区对应实践 | 支撑强度 | 差异与注意 |
|---|---|---|---|
| 配置即契约，缺失/非法在启动期失败 | ML 配置债；Pydantic fail-fast | 强 | 配置项应有测试与显式默认，不能把占位符当合法值 |
| 输入 schema 校验前移 | Data Validation for ML；ML Test Score 的配置/数据测试 | 强 | 校验越早，修复成本越低 |
| 实验必须报告指标与设置 | NeurIPS Paper Checklist | 强 | 科研报告层要求，支撑 A 的“真实指标”默认 |
| 指标必须有定义与文档卡 | HuggingFace Evaluate metric card；MLPerf 每基准 quality metric 与规则 | 强 | 这些来源要求真实指标有范围/方向/计算方式，**不支持语义为空的占位符** |
| 名称映射到稳定标识 | Evaluation Cards 的稳定 ID / 别名解析 | 强 | 只支撑 B 的“命名稳定”部分，不等于占位语义合格 |
| 默认关闭、显式开启 | Fail-safe defaults；Kubernetes feature gates | 中强 | 支撑 C 的 opt-in 形态，不证明“混合优于 A” |
| 结构化校验只保证形状 | JSON Schema 结构校验规范 | 强 | 与 M1 一致：语法/名称通过 ≠ 语义合格 |
| 指标报告标准化 | Model Cards / Evaluation Cards | 中强 | 面向模型报告，非生成流水线，但目标一致 |

### 3.1 逐方案支持审计

| 方案 | 直接支持（T1） | 间接 / 反证 | 判定 |
|---|---|---|---|
| A 强制真实指标 | S-1 配置债、S-2 ML Test Score、S-3 Data Validation、S-10 Pydantic fail-fast、S-11 NeurIPS Checklist | 无实质反证 | **充足**（5 条直接） |
| B 规范占位 key | 0 条直接支持“占位指标可科研合格” | S-4/S-5/S-6 要求真实指标定义；S-7 只支持稳定命名 | **不充足**；只能作为显式 opt-in 的降级逃生口 |
| C 混合 | 默认分支继承 A；opt-in 分支由 S-12 fail-safe defaults、S-13 feature gates 支撑 | 无“混合优于 A”的实证 | **部分充足**；属工程折中，非外部验证的最优解 |

**支撑结论**：外部实践对 A 是强支撑；对 B 基本是反证（除“命名稳定”外）；对 C 只支撑“默认关闭 + 显式开启”的工程形态。用户已于 2026-12-08 裁决 **A（严格）**，因此 C 不实施；本审计用于确认 A 的支持强度并记录 B 的不足。

---

## 4. 验收（M2）

| ID | 判据 | 可离线验证 |
|---|---|---|
| A-1 | 空/纯空白/非标识符 `metric_key` 在配置加载期被拒绝，错误含字段路径 | 是（单测） |
| A-2 | Stage 9 缺 `metrics` 时 PAUSED 并给出修复提示，不再静默回退 | 是（单测/桩） |
| A-3 | 蓝图必须声明 metric，或显式记录 `metric_source=config|placeholder` | 是（单测） |
| A-4 | `primary_metric` 作为通用 key 需显式 opt-in；默认路径不再隐式通过 | 是（单测） |
| A-5 | 入口 `METRIC_DEF` 可解析性继续由 M1 拦截，不重复实现 | 是（回归） |
| A-6 | 合法自定义指标（如 `accuracy`、`exclusion_95cl`）无新增误报 | 是（回归） |
| A-7 | `metric_source` 在 spec/日志/决策记录可查，占位符路径可审计 | 是（日志断言） |

**非目标**：不新增单个巨型门禁；不改变 evidence 数值契约；不承诺提高指标科研质量；不合并 M3 的修复事务化。

---

## 5. 风险与开放问题

| ID | 风险 / 问题 | 处置 |
|---|---|---|
| R-1 | 强制真实指标会暂停部分探索型主题 | C 方案保留显式 opt-in + 决策记录 |
| R-2 | 旧配置/旧 run 的 `primary_metric` 兼容 | 显式 opt-in；迁移期给出清晰错误与示例 |
| R-3 | 蓝图 metric 与 plan metric 冲突 | 以蓝图为准但必须可追溯到 plan；冲突记 WARN |
| Q-1 | `primary_metric` 是否可作为合格科研指标 | **已裁决（2026-12-08）：A（严格）**；B/C 不纳入 M2 实施 |
| Q-2 | 方向（higher/lower）是否纳入 M2 强制项 | 本批只登记 F-4；实施时再裁决 |

---

## 6. 来源

| # | 来源 | 层 | 版本 / 日期 | 链接 |
|---|---|---|---|---|
| S-1 | Sculley et al., *Hidden Technical Debt in Machine Learning Systems*（§6 Configuration Debt） | T1 | NeurIPS 2015 | https://papers.nips.cc/paper_files/paper/2015/file/86df7dcfd896fcaf2674f757a2463eba-Paper.pdf |
| S-2 | Breck et al., *The ML Test Score: A Rubric for ML Production Readiness and Technical Debt Reduction* | T1 | IEEE Big Data 2017 | https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/aad9f93b86b7addfea4c419b9100c6cdd26cacea.pdf |
| S-3 | Breck et al., *Data Validation for Machine Learning* | T1 | SysML 2019 | https://www.sysml.cc/doc/2019/167.pdf |
| S-4 | *Evaluate & Evaluation on the Hub: Better Best Practices for Data and Model Measurements*（metric card） | T1 | arXiv 2210.01970v2 | https://arxiv.org/pdf/2210.01970v2.pdf |
| S-5 | MLCommons, *MLPerf Inference: Datacenter*（每基准 quality metric） | T1 | V3.1 页面 | https://mlcommons.org/benchmarks/inference |
| S-6 | MLCommons, *MLPerf Inference Rules* | T1 | master（adoc） | https://raw.githubusercontent.com/mlcommons/inference_policies/master/inference_rules.adoc |
| S-7 | *Evaluation Cards: An Interpretive Layer for AI Evaluation Reporting* | T1 | arXiv 2606.09809 | https://arxiv.org/html/2606.09809 |
| S-8 | Mitchell et al., *Model Cards for Model Reporting* | T1 | arXiv 1810.03993 | https://arxiv.org/pdf/1810.03993 |
| S-9 | *JSON Schema Validation: A Vocabulary for Structural Validation of JSON* | T1 | 2019-09 | https://json-schema.org/draft/2019-09/json-schema-validation |
| S-10 | Pydantic Docs, *Configuration* / fail-fast validation | T1 | latest（访问 2026-12-08） | https://pydantic.dev/docs/validation/latest/api/pydantic/config/ |
| S-11 | NeurIPS'24 Author Checklist（实验设置与指标报告；经 arXiv 2411.03417 复核） | T1 | NeurIPS 2024 | https://arxiv.org/pdf/2411.03417 |
| S-12 | Saltzer & Schroeder, *The Protection of Information in Computer Systems*（Fail-safe defaults） | T1 | 1975 | https://cgi.cse.unsw.edu.au/~cs9242/15/papers/Saltzer_Schroeder_75.pdf |
| S-13 | Kubernetes Docs, *Feature Gates*（Alpha 默认关闭、显式开启） | T1 | v1.35（访问 2026-12-08） | https://kubernetes.io/docs/reference/command-line-tools-reference/feature-gates/ |

补充：B-38 总体取证见 [Stage 10 契约预检调研](./arc-stage10-contract-preflight-20261208.md)。
