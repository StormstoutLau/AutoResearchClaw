---
id: arc-identifiability-execution-path-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-16
depends: [arc-identifiability-execution-path-IMPLEMENTATION]
upstream: arc-identifiability-execution-path-IMPLEMENTATION
---

# 验收清单：O-5 执行面回归测试

> **Spec 步骤**：T1。逐项绑定 E1 证据。

## 1. 功能验收

| # | 验收项 | 证据 | 结论 |
|---|---|---|---|
| C-1 | 真实 `_execute_code_generation` 走到门：声明一致 ⇒ `DONE`，report `status=pass`，gate `pass` 且 `grant` 仍记录 | `test_declared_and_consistent_passes_and_continues` | ✅ |
| C-2 | 声明被违反 ⇒ `FAILED` + `exit_class=unidentifiable`，report `status=fail` 且码为 `identifiability_hyperparam_drift` | `test_declared_but_violated_fails_as_unidentifiable_before_grant` | ✅ |
| C-3 | 违反时**不进入** grant 门（gate_report 无 `grant` 行） | 同上 | ✅ |
| C-4 | 无声明块 ⇒ `DONE`，gate `warn`（`exit_class=unidentifiable`，`reason=identifiability_undeclared`），report `status=undeclared`，`grant=pass` | `test_undeclared_blueprint_warns_and_continues` | ✅ |
| C-5 | gate 顺序 `evidence < identifiability < grant` | `test_identifiability_gate_sits_between_evidence_and_grant` | ✅ |
| C-6 | `identifiability_report.json` 在失败分支进入 `StageResult.artifacts` | `test_declared_but_violated_fails_as_unidentifiable_before_grant` | ✅ |

## 2. 测试与回归

| 项 | 读数 |
|---|---|
| 新文件 `test_p373_identifiability_execution_path.py` | **4 passed**（17.25 s） |
| 相关回归 `test_p367 + test_p368 + test_p372 + test_p373` | **82 passed**（17.06 s） |
| 依赖 | 零新增第三方依赖 |

## 3. 与 DESIGN 的偏差（已回写）

| # | 偏差 | 处置 |
|---|---|---|
| — | 无 | — |

## 4. 未覆盖与风险

| # | 事项 | 处置 |
|---|---|---|
| O-1 | C 站真实 LLM 的首次现场 run 未做 | 成本约 62 分钟 / 约 4800 万 tokens（p343 参考），留观察项；本批只覆盖真实函数的执行面 |
| O-2 | 合成项目的探针形状取自既有夹具，不含真实生成中的 repair / CodeAgent 路径 | 两条路径在 evidence 门后汇合；门本身的输入契约一致 |

## 5. 回退确认

删除测试文件即完全回退；无生产代码、配置或落盘格式变更。
