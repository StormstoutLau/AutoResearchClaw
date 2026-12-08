---
id: arc-stage10-metric-contract-upstream-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-08
depends: [arc-stage10-metric-contract-upstream-IMPLEMENTATION]
upstream: arc-stage10-metric-contract-upstream-IMPLEMENTATION
---

# 检查表：P-332（B-38 M2-A）

## 1. 功能验收（DoR / DoD）

| ID | 判据 | DoR（前置） | DoD（通过条件） | 证据 |
|---|---|---|---|---|
| A-1 | 非法 `metric_key` 在配置加载期拒绝 | P-331 裁决 A | 空串/纯空白/自由文本/含分隔符均 `ValueError`；合法 token 通过 | `test_config_rejects_malformed_metric_key`、`test_config_accepts_canonical_metric_keys` |
| A-2 | Stage 9 缺 metrics 或仅占位 → PAUSED | guard 现有三键路径 | `plan_meta.json` 含 `metric_gap`；不写 `exp_plan.yaml` | `_metric_contract_gap` 3 例 + `test_rc_executor` schema-deficit |
| A-3 | plan graph 不再发明 metric | derive 现有调用 | 无 metrics 抛 `ValueError`；有 metrics 时节点 metric 一致 | `test_add_experiment_nodes_requires_metrics`、`test_add_experiment_nodes_uses_declared_metric` |
| A-4 | Stage 10 优先 plan metric | `exp_plan.yaml` 可读 | list/dict 形态取第一个非占位；坏 YAML 返回 `""` | `test_plan_metric_*` 4 例 |
| A-5 | 蓝图盖章权威 metric | 架构 prompt 已加 `metric:` 要求 | 无 metric 注入；占位被真实覆盖；真实声明在 caller 占位时保留 | `test_blueprint_metric_is_injected` 等 3 例 |
| A-6 | metric 来源可审计 | Stage 10 写盘路径 | `stage-10/metric_source.json` 含 metric/source/config/plan/blueprint | 代码路径 + 全量回归 |
| A-7 | 合法自定义指标无新增误报 | M1/P-330 回归基线 | `accuracy`、`exclusion_95cl`、`hit@k` 通过 | `test_config_accepts_canonical_metric_keys` |

## 2. 文档一致性

| 检查项 | 结果 |
|---|---|
| RESEARCH §2.3/§2.5 与 DESIGN 依据一致 | ✅ |
| DESIGN D-332-1..6 与 IMPLEMENTATION 改动/回退一一对应 | ✅ |
| CHECKLIST A-1..A-7 可回指测试名 | ✅ |
| 未承诺 M3 / 数值契约 / 指标质量 | ✅ |
| RESEARCH 版本 1.0 与 front-matter 一致 | ✅ |

## 3. TDD

| 项 | 结果 |
|---|---|
| 先写失败测试 | ✅ `ImportError`（collect error） |
| 目标形态 + 反例形态 | ✅ 合法/非法、缺失/占位/真实、list/dict/坏 YAML |
| 红→绿记录 | ✅ IMPLEMENTATION §4 |

## 4. 全量与门禁

| 项 | 结果 |
|---|---|
| 定向 `test_p332` | 22 passed |
| 相关回归（16 套件） | 428 passed |
| 全量 `tests` | 4995 passed / 111 skipped / 6 failed（6 项均为本机既有环境失败：Keras 3 ×4、Windows bash 路径、shell hook；较 P-331 的 4973 恰好 +22 条本批测试） |
| dc_validator | ✅ 4 文件 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 锚点全部真实 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ batch P-332 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=327） |
| pre-commit | ✅ 全部通过 |

## 5. 取证矩阵（E1）

| 取证手段（等级） | 覆盖项 | 结果 |
|---|---|---|
| `pytest tests/test_p332_metric_contract_upstream.py -q`（E1） | A-1..A-5 | ✅ 22 passed |
| `pytest` 16 套件（E1） | A-2/A-5/A-7 及 M1 回归 | ✅ 428 passed |
| `git diff` 复核 7 文件（E1） | 变更边界 | ✅ 无越界文件 |
| 静态读码 + 行号（E3） | A-6 metric_source | ✅ 见 DESIGN §5 |
| 全量 `pytest`（E1） | 全局无回归 | ✅ 4995 passed / 6 既有环境失败 / 111 skipped |

## 6. 边界与回退

| 项 | 结果 |
|---|---|
| 未改 `metric_contract.py` 数值契约 | ✅ |
| 未改 evidence 失败语义 | ✅ |
| 未实施 M3 修复事务化 | ✅ |
| 未引入新依赖 | ✅ |
| 回退点覆盖全部 7 个代码/提示词文件 | ✅ DESIGN §8 |

## 7. Review（一致性 + 验收，独立 pass）

> `[自查·单视角]`（RULE-4）：四份文档完稿后独立复核；证据矩阵见 §5。

- [x] 四份文档均在实现前/实现中完稿，review 为独立 pass
- [x] 派生需求已登记：`metric_source.json`、占位保留规则、旧蓝图 WARN 回退均在 DESIGN D-332-5/6
- [x] RESEARCH §2.3 S0 / §2.5 工具复用结论在 DESIGN §2 被使用
- [x] DESIGN §3 模块在 IMPLEMENTATION §1 均有对应文件
- [x] IMPLEMENTATION 的 A-1..A-7 在 CHECKLIST §1 均有验收项
- [x] 无文档间矛盾；术语一致（metric / metric_key / placeholder）
- [x] 双向引用完整：RESEARCH ↔ DESIGN ↔ IMPLEMENTATION ↔ CHECKLIST
- [x] 断言延续：P-331 的 A（严格）裁决在 DESIGN D-332-3/4 保持
- [x] 每条 ✅ 绑定测试名或 E1 读数（§1/§5）
