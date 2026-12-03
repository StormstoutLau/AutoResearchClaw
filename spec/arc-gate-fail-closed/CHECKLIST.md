---
id: arc-gate-fail-closed-CHECKLIST
type: design
version: 1.0
status: pending
date: 2026-12-04
depends: [arc-gate-fail-closed-IMPLEMENTATION]
upstream: arc-gate-fail-closed-IMPLEMENTATION
---

# 检查表：门禁 fail-closed 加固（登记批）

## 1. 登记核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | P-278 登记 | PROGRESS 行存在，status=planned，链接本 spec | ✅ |
| C-2 | 四文档齐全 | RESEARCH/DESIGN/IMPLEMENTATION/CHECKLIST 均存在 | ✅ |
| C-3 | 未实施 | 无代码改动；四份文档均写明未实施 | ✅ |
| C-4 | session | 5/5，finalize digest 绑定四文档 | ✅ |
| C-5 | 边界 | 不改 P-275 警告语义、不改 P-277 只读审计 | ✅ |

## 2. 实施后验收（另开实施批）

| 决策 | 验收要点 |
|---|---|
| D-278-1 | claims 缺失/空 → Stage 20/23 失败；optional 时显式 skipped |
| D-278-2 | hallucinated>0 → Stage 23 失败；warn 模式保持旧行为 |
| D-278-3 | REJECT → Stage 22 失败；sanitize 模式保持旧行为 |
| D-278-4 | strict_stats 下 Stage 14 失败；默认只写 degraded |
| D-278-5 | 六类回归测试；gate_report 含 exit_class 与锚点 |

## 3. 门禁（登记批）

| 门禁 | 结果 |
|---|---|
| dc_validator | 通过（13 文件，0 违规） |
| step-gate | 5/5 通过 |
| verify-anchor | 6 真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-272..P-278，digest_bound=7） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--check`） |
| pre-commit | 全绿 |
