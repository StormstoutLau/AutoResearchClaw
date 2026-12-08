---
id: arc-stage10-metric-contract-upstream-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-stage10-metric-contract-upstream-DESIGN, arc-stage10-metric-contract-upstream-RESEARCH]
upstream: arc-stage10-metric-contract-upstream-DESIGN
---

# 实施：P-332 metric 契约上游（B-38 M2-A）

## 1. 改动清单

| 文件 | 内容 | 接口 / 回退点 |
|---|---|---|
| `researchclaw/config.py` | `_METRIC_KEY_RE` + `ExperimentConfig.__post_init__` 校验非空/单 token | 删除 `__post_init__` 即回退 |
| `researchclaw/pipeline/codegen_evidence.py` | `PLACEHOLDER_METRIC`、`is_placeholder_metric`、`ensure_metric_declaration`；`resolve_metric` 回退 WARN | 纯函数；停止调用即回退 |
| `researchclaw/pipeline/stage_impls/_experiment_design.py` | `_metric_contract_gap`；guard 增加 metrics/占位检查，`plan_meta.json` 记 `metric_gap` | 删除 `_metric_gap` 条件即回退 |
| `researchclaw/plan/derive.py` | `add_experiment_nodes` 无 metrics 抛 `ValueError`，删除占位兜底 | 恢复 `or ["primary_metric"]`（不推荐） |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | `_plan_metric`；Stage 10 优先 plan metric；写 `stage-10/metric_source.json` | 恢复 config-first |
| `researchclaw/pipeline/code_agent.py` | `self._metric` + `_write_canonical_blueprint` 调 `ensure_metric_declaration` | 移除调用 |
| `researchclaw/prompts/shared.py` | 架构 prompt 增 `metric:` 硬要求与 YAML 示例 | 提示词层，回退为文本 |
| `tests/test_p332_metric_contract_upstream.py` | 22 例：配置 9、Stage 9 gap 3、derive 2、plan metric 4、蓝图盖章 3、端到端 1 | 新增测试，无回退 |
| `tests/test_rc_executor.py` | schema-deficit 期望键增加 `metrics` | 随语义更新 |

## 2. 依赖与兼容

- **零新增依赖**：仅 stdlib `re` 与现有 PyYAML。
- Python 下限：`__post_init__`、`re`、dataclass 均为 3.9+；CI 覆盖 3.11–3.14。
- 兼容：`blueprint.metric` 为新增可选字段；`metric_source.json` 为新增文件；旧蓝图走 `resolve_metric` 受控回退并 WARN。
- 无数据库/配置 schema 迁移；非法 `metric_key` 是唯一破坏性输入（按 A 预期拒绝）。

## 3. 低效操作排除

| 候选操作 | 排除理由 |
|---|---|
| 在 Stage 10 生成后才发现 metric 缺失 | p327 已在 3853s 后失败；guard 前移 |
| 为 metric 校验引入 pydantic/jsonschema | 只校验结构，且引入第二套配置体系；见 RESEARCH §2.5 |
| 每轮修复重新解析全量 YAML | 只在 Stage 10 开始解析一次 exp_plan；`_plan_metric` 为纯函数 |
| 无条件覆盖蓝图 metric | 会破坏 B-34 M6 文档声明优先；采用“真实 caller 才覆盖”的折中 |
| 硬失败旧蓝图无 metric | 旧 run/resume 不可恢复；保留 WARN + `metric_source.json` |

## 4. TDD 红→绿记录

| 阶段 | 命令 | 读数 |
|---|---|---|
| 红（实现前） | `pytest tests/test_p332_metric_contract_upstream.py -q` | `ImportError: cannot import name 'ensure_metric_declaration'`（collection error，0 通过） |
| 绿（实现后） | 同上 | `22 passed` |
| 相关回归 | 16 套件（rc_executor/plan/code_agent/budget/evidence/M1 等） | `428 passed` |
| 全量 | `pytest tests -q` | `4995 passed / 111 skipped / 6 failed`（6 项为本机既有环境失败，较 P-331 的 4973 +22） |

红→绿覆盖目标形态与反例形态：合法/非法 config、缺失/占位/真实 metric、无 metrics 抛错、plan YAML 的 list/dict/坏 YAML、蓝图注入/覆盖/保留。

## 5. Review（实施，独立 pass）

> `[自查·单视角]`（RULE-4）：同 agent 在文档与代码完稿后独立复核。

- [x] 依赖版本真实存在：零新增依赖；只用到 stdlib `re` 与既有 PyYAML
- [x] stdlib API 下限：`__post_init__`/`re`/dataclass 在 3.9+ 可用（CI 3.11–3.14）
- [x] 所有接口签名可实现：SEE DESIGN §5；现有调用点仅 2 处 `resolve_metric`
- [x] 无虚构库/函数：`is_placeholder_metric`、`ensure_metric_declaration`、`_plan_metric`、`_metric_contract_gap` 均在本文档与代码中同名存在
- [x] 兼容性声明已验证：`blueprint.metric` 新增可选；`metric_source.json` 新增；旧蓝图 WARN 回退
- [x] 低效操作已排除：§3 非空

