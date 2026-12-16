---
id: arc-identifiability-execution-path-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-identifiability-execution-path-DESIGN]
upstream: arc-identifiability-execution-path-DESIGN
---

# 实施：一个测试文件，四个用例

> **Spec 步骤**：T1。生产代码零改动。

## 1. 改动清单

| # | 文件 | 改动 |
|---|---|---|
| 1 | [test_p373_identifiability_execution_path.py](../../tests/test_p373_identifiability_execution_path.py) | 新增 4 例：三态（pass / fail / undeclared）+ 顺序断言；夹具含合成健康项目、预置蓝图、桩 LLM |

## 2. 用例对照

| 用例 | 覆盖 |
|---|---|
| `test_declared_and_consistent_passes_and_continues` | 声明一致 ⇒ `DONE`；report `status=pass`；gate `identifiability=pass`；`grant=pass` 仍在 |
| `test_declared_but_violated_fails_as_unidentifiable_before_grant` | 设计 99 / 代码 16 ⇒ `FAILED` + `exit_class=unidentifiable`；report `status=fail` + 码 `identifiability_hyperparam_drift`；`identifiability_report.json` 进 artifacts；gate 记录 `fail` + `unidentifiable`；**无 `grant` 记录** |
| `test_undeclared_blueprint_warns_and_continues` | 无声明块 ⇒ `DONE`；report `status=undeclared`；gate `warn` + `exit_class=unidentifiable` + `reason=identifiability_undeclared`；`grant=pass` |
| `test_identifiability_gate_sits_between_evidence_and_grant` | gate_report 顺序 `evidence < identifiability < grant` |

## 3. 夹具要点

- 桩 LLM：`chat` 返回固定的五文件回复（`filename:` 块），`chat_with_tools` 转发；不触网。
- 配置：`experiment.mode=sandbox`、`code_agent.enabled=False`（走 legacy 单发路径）、
  `sandbox.python_path=sys.executable`、`metric_key=f1`。
- 蓝图：`architecture_spec.json` 预置 `files[].generation_order`、`symbols`、`metric` 与
  `identifiability` 块（三态共用同一夹具，只改变 `identifiability`）。
- 计划：`stage-09/exp_plan.yaml` 声明 `baselines: baseline`、`proposed_methods: proposed`、
  `ablations: ablation_a`，与声明块的 `condition_ref` 对齐。

## 4. 读数

| 项 | 读数 |
|---|---|
| 新文件 | **4 passed**（17.25 s） |
| 相关回归 | 见 CHECKLIST §2 |
| 依赖 | 零新增 |
| 生产代码 | 零改动 |

## 5. 回退

删除该测试文件即可；无生产代码、配置或落盘格式变化。
