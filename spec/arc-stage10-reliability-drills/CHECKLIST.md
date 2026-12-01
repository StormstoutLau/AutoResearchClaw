---
id: arc-stage10-reliability-drills-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-01
depends: [arc-stage10-reliability-drills-IMPLEMENTATION]
upstream: arc-stage10-reliability-drills-IMPLEMENTATION
---

# 检查表：B 站可靠性演练 R1/R3/R4/R9（P-255 / R-253b）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | R1 kill -9 | 子进程持 lease 后被 SIGKILL；orphan 1 条；lease 非 live | ✅ |
| C-2 | R1 幂等 | 重复 reconcile 不追加 `orphans.json` | ✅ |
| C-3 | R3 PID 复用 | 存活 PID + `pid_start_time` 不匹配 → 不判活；产生 orphan | ✅ |
| C-4 | R4 并发 | 两进程同时 acquire：1 acquired + 1 LeaseBusy | ✅ |
| C-5 | R4 ready proof | ready.json 的 pid == winner pid，stage=12 | ✅ |
| C-6 | R4 fencing | winner 释放后 third acquire fencing=2 | ✅ |
| C-7 | R9 健康 effect | 连续两次 run_pending 只执行 1 次 | ✅ |
| C-8 | R9 毒 effect | 副作用后抛异常：首次 failed，二次不重放 | ✅ |
| C-9 | 部署可复现 | 快照 commit/sha256/大小已记录；站上 Python 3.12.3 | ✅ |
| C-10 | 证据落盘 | `probes/b-station-drills.json`，`ok=true` | ✅ |
| C-11 | 本地复核 | Windows Python 3.13.5 四项同样 PASS | ✅ |
| C-12 | 生产零改动 | 未修改 lease/orphan/ready/outbox | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5 |
| verify-anchor | 全真实（0 硬性） |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch，digest_bound=1） |
| console_gen | 一致 |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |
