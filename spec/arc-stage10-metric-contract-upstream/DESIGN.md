---
id: arc-stage10-metric-contract-upstream-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-stage10-metric-contract-upstream-RESEARCH]
upstream: arc-stage10-metric-contract-upstream-RESEARCH
---

# 设计：Stage 10 metric 契约上游策略（B-38 M2-A / P-332）

## 1. 目标

让“真实 metric”在进入代码生成前就确定，并让配置、Stage 9 plan、plan graph、蓝图、入口 `METRIC_DEF` 使用同一个 token：

```
config（语法合法） → Stage 9 metrics（真实、非占位） → plan graph（不发明）
    → Stage 10 读 plan metric → 蓝图 metric 字段（权威写盘）
    → 入口 METRIC_DEF（M1 保证可解析） → evidence 名称一致
```

## 2. 设计依据

| 依据 | 设计决策 |
|---|---|
| p327：config 默认 `primary_metric` 被静默带到 evidence | config 边界校验 + Stage 9 必填 + derive 禁止兜底 |
| M2 RESEARCH §2.3/§2.5：A 档、S0、标准工具复用检查 | 只实施 A；stdlib 自研，不引入新依赖 |
| P-331 用户裁决 Q-1=A | 不提供 `primary_metric` opt-in 放行路径 |
| B-34 M6：蓝图 metric 是出口门禁依据 | 蓝图写盘时由权威 metric 盖章；真实声明优先于占位 caller |
| M1：入口可解析性已前移 | 不重复实现 |

## 3. 架构与数据流

| 层 | 组件 | 变更 |
|---|---|---|
| 配置层 | `ExperimentConfig` | `__post_init__` 校验 `metric_key`：非空、单 token（`[A-Za-z_][A-Za-z0-9_.@/-]*`） |
| Stage 9 | `_metric_contract_gap()` + schema-deficit guard | 缺 metrics 或仅 `primary_metric` → PAUSED，`plan_meta.json` 记 `metric_gap` |
| plan graph | `add_experiment_nodes()` | 无 metrics 抛 `ValueError`，删除 `["primary_metric"]` 兜底 |
| Stage 10 | `_plan_metric()` | 从 `exp_plan.yaml` 取第一个非占位 metric；无则回落 config 并 WARN |
| 蓝图 | `ensure_metric_declaration()` + `CodeAgent._metric` | 权威 metric 写入蓝图；caller 为占位且蓝图已有真实 metric 时保留蓝图值 |
| 审计 | `stage-10/metric_source.json` | 记录 `metric/source/config_metric/plan_metric/blueprint_metric` |

## 4. 控制流

1. **配置加载**：非法 `metric_key` 立即 `ValueError`（字段路径 `experiment.metric_key`）。
2. **Stage 9**：LLM plan 解析后，若 `_metric_contract_gap(plan)` 非空，写 `plan_meta.json` 并 `StageStatus.PAUSED`；不写 `exp_plan.yaml`。
3. **plan graph**：`add_experiment_nodes` 缺 metrics 直接抛错（防御性，正常路径已被第 2 步拦截）。
4. **Stage 10 开始**：`_plan_metric(exp_plan)` 优先；占位符跳过；无真实值回落 config 并 WARN。
5. **蓝图写盘**：`CodeAgent.generate` 记录权威 metric；`_write_canonical_blueprint` 调 `ensure_metric_declaration`。
6. **入口/evidence**：沿用 M1 与 B-34 M6，名称一致性由现有门禁检查。

## 5. 接口

```python
# config.py
@dataclass(frozen=True)
class ExperimentConfig:
    def __post_init__(self) -> None: ...   # metric_key 非空 + token 校验

# codegen_evidence.py
PLACEHOLDER_METRIC = "primary_metric"
def is_placeholder_metric(name: str) -> bool: ...
def ensure_metric_declaration(
    blueprint: dict[str, Any] | None, metric: str,
) -> bool: ...                              # True = 蓝图被修改

# _experiment_design.py
def _metric_contract_gap(plan: Any) -> str:
    # "" | "metrics_missing" | "metrics_placeholder"

# _code_generation.py
def _plan_metric(exp_plan: str) -> str: ...  # 非占位、可解析；否则 ""

# plan/derive.py
def add_experiment_nodes(plan, experiment_plan) -> dict:
    # raises ValueError when no metrics
```

`stage-10/metric_source.json`：

```json
{
  "metric": "auroc",
  "source": "blueprint|plan|config",
  "config_metric": "primary_metric",
  "plan_metric": "auroc",
  "blueprint_metric": "auroc"
}
```

## 6. 决策（含被拒绝方案）

| ID | 决策 | 被拒绝方案 | 拒绝理由 / 代价 |
|---|---|---|---|
| D-332-1 | config 用 stdlib 正则做边界校验 | 仅在 Stage 9 校验 | 非法 config 会进入产物与日志；代价是配置加载更严格，需迁移非法旧配置 |
| D-332-2 | 复用 schema-deficit guard 增加 metric 检查 | 新建独立 guard | 两套 PAUSED 路径会漂移；代价是 `missing_required_keys` 语义扩展 |
| D-332-3 | derive 无 metrics 抛错 | 保留 `["primary_metric"]` 兜底 | 兜底正是 p327 根因；代价是直接调用 derive 的旧代码需显式提供 metrics |
| D-332-4 | Stage 10 优先 plan metric | 继续 config-first | p327 的 `primary_metric` 会覆盖真实设计；代价是需解析 exp_plan YAML |
| D-332-5 | 蓝图写盘时盖章权威 metric，但保留蓝图已有的真实 metric（caller 为占位时） | 完全信任 LLM 声明 / 无条件覆盖 | 信任 LLM 会重现 mismatch；无条件覆盖会破坏 B-34 M6 的“文档声明优先”；折中保留两者 |
| D-332-6 | 旧蓝图无 metric 时保留 `resolve_metric` 回退并 WARN | 硬失败 | 旧 run/resume 会不可恢复；代价是迁移期仍有一次受控回退，已在 `metric_source.json` 可见 |

### ADR-0010 三问

1. **放哪层？** Layer-1（运行时校验与写盘契约），非工具/服务。
2. **激活条件？** 每次配置加载、Stage 9、Stage 10 运行即激活；无独立开关。
3. **未激活副作用 = 0？** 不引入后台进程/网络/新依赖；仅在现有路径内做纯函数校验与 JSON 写盘。

## 7. 边界

- **职责外**：不判断某主题应使用哪个科学指标；不评价指标质量；不改 `metric_contract.py` 的数值契约；不做 M3 修复事务化。
- **能力边界**：静态校验无法证明 plan metric 的科研正确性，只能保证“非占位、可解析、跨层一致”。
- **兼容边界**：旧蓝图为迁移期保留受控回退并 WARN；新蓝图一律盖章。

## 8. 回退点

| 变更 | 回退方式 |
|---|---|
| config 校验 | 删除 `__post_init__` 与 `_METRIC_KEY_RE` |
| Stage 9 guard | 删除 `_metric_gap` 条件，保留原三键 guard |
| derive 抛错 | 恢复 `or ["primary_metric"]`（不推荐） |
| Stage 10 plan metric | 恢复 `metric = config.experiment.metric_key` |
| 蓝图盖章 | 移除 `ensure_metric_declaration` 调用 |
| `metric_source.json` | 纯新增文件，可直接停止写入 |

无 schema 迁移、无数据迁移；`blueprint.metric` 为新增可选字段，旧读取方忽略即可。

## 9. Review（设计，独立 pass）

> `[自查·单视角]`（RULE-4）：同 agent 在文档完稿后独立复核；结论只作标记，不直接改写实现。

- [x] 设计基于已验证的调研结论：RESEARCH §2.3 S0 + P-331 §3.1 审计
- [x] 无未经验证的假设：A/B/C 支持度、用户裁决 A 均有出处
- [x] 无论证驱动的归因扭曲：p327 归因于占位符链条，未裁剪其他因素
- [x] 替代方案 ≥2 且已否决：D-332-1..6 每项含被拒方案与代价
- [x] 职责外 / 能力边界已区分：不裁决指标科学性（职责外），只保证非占位/可解析/一致（能力边界）
- [x] ADR-0010 三问已答：Layer-1、运行即激活、无未激活副作用

