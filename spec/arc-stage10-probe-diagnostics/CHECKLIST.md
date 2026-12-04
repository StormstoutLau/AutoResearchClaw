---
id: arc-stage10-probe-diagnostics-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-04
depends: [arc-stage10-probe-diagnostics-IMPLEMENTATION]
upstream: arc-stage10-probe-diagnostics-IMPLEMENTATION
---

# 检查表：Stage 10 失败可诊断性（P-290）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | D-290-1 失败也写 profile | impl 返回 FAILED 时 `protocol_profile.json` 仍存在且含模型统计 | ✅ |
| C-2 | D-290-1 DONE 不回归 | DONE 路径仍登记 `protocol_profile.json`，实际写入由 finally 完成 | ✅ |
| C-3 | D-290-1 agent 模式跳过 | collider_agent / `_AGENT_PLAN_SPECS` 不写 profile | ✅（代码分支） |
| C-4 | D-290-1 写入失败可容忍 | helper 捕获异常，仅 debug 日志 | ✅（代码分支） |
| C-5 | D-290-2 诊断字段 | `failed_step/target/expected/actual/error/traceback_tail/anchors` 齐全 | ✅ |
| C-6 | D-290-2 期望契约 | train 失败 `expected` 含 `train_model(config, dataset)` | ✅ |
| C-7 | D-290-2 实际签名 | 错签名项目 `actual == "(model, X_train, y_train, config)"` | ✅ |
| C-8 | D-290-2 traceback 尾部 | 非空且不超过 20 行 | ✅ |
| C-9 | D-290-2 gate/artifacts | probe=fail 记录含 `stage-10/probe_report.json` 锚点与 `failed_step/target`；失败 StageResult artifacts 含两个新文件 | ✅（代码分支） |
| C-10 | D-290-2 写失败不影响失败态 | `write_probe_diagnostics` 返回 None，调用方不追加 artifact | ✅（代码分支） |
| C-11 | 定向测试 | probe/诊断/隔离 4 套 66 passed | ✅ |
| C-12 | 相关回归 | executor + simulated guard 235 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5（research design implement verify finalize） |
| verify-anchor | 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（digest_bound=1） |
| console_gen | 一致 |
| repo_stats | 一致 |
| pre-commit | 全绿 |
