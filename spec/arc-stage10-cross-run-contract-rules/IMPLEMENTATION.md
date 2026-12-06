---
id: arc-stage10-cross-run-contract-rules-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: [arc-stage10-cross-run-contract-rules-DESIGN]
upstream: arc-stage10-cross-run-contract-rules-DESIGN
---

# 实施：Stage 10 跨轮契约规则与构造签名提示（P-301）

## 1. 改动

| 文件 | 变更 |
|---|---|
| `researchclaw/pipeline/integration_probe.py` | 新增 `_monitor_ctor_failure`；`repair_issues` 增加构造签名分支 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 新增 `_cross_run_contract_rules`、`_entrypoint_skeleton`；CodeAgent `pkg_hint` 注入跨轮规则；入口提示附加确定性骨架 |
| `tests/test_p301_contract_rules.py` | 新增 6 例：构造提示命中/不误伤、固定规则、兄弟 run 经验摘要、空 run_dir、入口骨架 |

## 2. 行为

- monitor 构造签名不匹配 → 修复提示说明探针按 `cls(config, model, dataset)` 传参，`window`/`detect_z` 必须在 `__init__` 内从 `config` 派生。
- CodeAgent 生成前注入固定契约规则（数据入口返回 dict、monitor 构造顺序、`score()` 用绝对时间下标、禁止改名、入口守卫与 METRIC_DEF），并附最近 5 条 Stage 10 失败摘要。
- 入口生成提示包含声明符号桩、`__main__` 守卫与 METRIC_DEF 行。

## 3. 验证

- 定向 49 passed（`test_p301_contract_rules` + `test_integration_probe`）。
- 相关回归 457 passed（`-k "stage10 or codegen or probe or validator or entrypoint or monitor or import or p301"`）。

## 4. 边界

- 不新增 LLM 轮次；不改探针判定、修复预算与 legacy evolution overlay；经验摘要只读不写。
