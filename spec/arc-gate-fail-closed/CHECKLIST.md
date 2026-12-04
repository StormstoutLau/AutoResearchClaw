---
id: arc-gate-fail-closed-CHECKLIST
type: design
version: 1.1
status: accepted
date: 2026-12-04
depends: [arc-gate-fail-closed-IMPLEMENTATION]
upstream: arc-gate-fail-closed-IMPLEMENTATION
---

# 检查表：门禁 fail-closed 加固（P-278 已实施）

## 1. 登记核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | P-278 登记 | PROGRESS 行存在，status=planned，链接本 spec | ✅ |
| C-2 | 四文档齐全 | RESEARCH/DESIGN/IMPLEMENTATION/CHECKLIST 均存在 | ✅ |
| C-3 | 实施状态 | 代码与测试已落地；四份文档同步为已实施 | ✅ |
| C-4 | session | 5/5，finalize digest 绑定四文档 | ✅ |
| C-5 | 边界 | 不改 P-275 警告语义、不改 P-277 只读审计 | ✅ |

## 2. 实施后验收

| 决策 | 验收要点 | 结果 |
|---|---|---|
| D-278-1 | claims 缺失/空 → Stage 20/23 失败；optional 时显式 skipped | ✅ `E20_CLAIM_STREAM_MISSING` / `E23_CLAIM_STREAM_MISSING` |
| D-278-2 | hallucinated>0 或 integrity<0.8 → Stage 23 失败；warn 保持旧行为 | ✅ `E23_HALLUCINATED_CITATION`；verified 产物落盘 |
| D-278-3 | REJECT → Stage 22 失败；sanitize 保持旧行为 | ✅ `E22_FABRICATION_REJECT` |
| D-278-4 | strict_stats 下 Stage 14 失败；默认只写 degraded | ✅ `E14_STATISTICS_INVALID`；`statistics_validity` 落盘 |
| D-278-5 | 回归测试；gate_report 含 exit_class 与锚点 | ✅ 9 tests passed；`exit_class=fail_closed` |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 通过（四文档 + PROGRESS，0 违规） |
| step-gate | 5/5 通过（`specwf-p278-gate-fail-closed-implementation`） |
| verify-anchor | 全部锚点真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过 |
| 定向测试 | 9 passed（`tests/test_gate_fail_closed.py`） |
| 相关回归 | 434 passed（claim/gate/config/executor/citation/verifier） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--check`） |
| pre-commit | 全绿 |
