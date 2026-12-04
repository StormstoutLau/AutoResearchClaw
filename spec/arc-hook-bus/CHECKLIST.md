---
id: arc-hook-bus-CHECKLIST
type: design
version: 1.0
status: accepting
date: 2026-12-04
depends: [arc-hook-bus-IMPLEMENTATION]
upstream: arc-hook-bus-IMPLEMENTATION
---

# 检查表：Hook 总线、插件化与可观测（登记批）

## 1. 登记核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | P-287 登记 | PROGRESS 行存在，链接本 spec | ✅ |
| C-2 | P-288 登记 | 同上 | ✅ |
| C-3 | P-289 登记 | 同上 | ✅ |
| C-4 | O-1 观察项 | RESEARCH/DESIGN/IMPLEMENTATION 含触发条件与验收指标 | ✅ |
| C-5 | 实施状态 | P-287..P-289 均已实施 | ✅ |
| C-6 | session | 每批 5/5，digest 绑定 | ✅ |

## 2. 实施后验收（各自批次另填）

| 批次 | 验收要点 | 结果 |
|---|---|---|
| P-287 | 默认全关零行为；事件上下文；`hooks.jsonl`；单测 | ✅ 已实施（8 tests + 118 regression passed） |
| P-288 | 配置/插件注册；顺序/超时/失败策略；safe allowlist；boundary registry | ✅ 已实施（14 tests + 3 skipped；hook/HITL 57 passed） |
| P-289 | hook 并入 verdict 与 explain；只读事件订阅 | ✅ 已实施（21 tests passed） |

## 3. 门禁（登记批）

| 门禁 | 结果 |
|---|---|
| P-287 定向测试 | 8 passed；runner/config/journal/verdict 118 passed |
| P-288 定向测试 | 14 passed + 3 skipped；hook/HITL 57 passed；仅 Windows shell 环境项失败 |
| P-289 定向测试 | 21 passed；verdict hooks 摘要、explain、只读订阅、链完整性 |
| dc_validator | 通过（4 文件，0 违规） |
| step-gate | 3 个 session 各 5/5 |
| verify-anchor | 每个 session 6 真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-287..P-289，digest_bound=3） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--check`） |
| pre-commit | 全绿 |

## 4. 观察项 O-1 判据

| 判据 | 当前 |
|---|---|
| 动态 Agent ≥3 类/阶段 | 未满足（静态阶段执行器） |
| 需跨进程节点级恢复 | 未满足（run 级 checkpoint 足够） |
| 需图 UI/时间旅行 | 未满足 |
| 结论 | 保持观察，不实施 |
