---
id: arc-stage10-runtime-reliability-CHECKLIST
type: design
version: 1.1
status: accepted
date: 2026-12-01
depends: [arc-stage10-runtime-reliability-IMPLEMENTATION]
upstream: arc-stage10-runtime-reliability-IMPLEMENTATION
---

# 检查表：B 站运行可靠性（P-251 / W5）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | lease 身份 | acquire 后 `boot_id/pid_start_time` 落盘；release 保留 | ✅ |
| C-2 | 判活 | 死 PID / released lease → 不 live；自身 lease → live | ✅ |
| C-3 | 身份不可得 | `boot_identity` 返回空时 `is_lease_live` 回退 PID，不误杀 | ✅ |
| C-4 | supervisor 回收 | `_clear_stale_lease` 使用 `is_lease_live` | ✅ |
| C-5 | ready proof | `ready.json` 含 boot_id/pid/stage/attempt/ready_at，可读回 | ✅ |
| C-6 | orphan | 过期 lease → 一条记录；重复调用幂等；不改 StageStatus | ✅ |
| C-7 | live lease | 自身 lease 不产生 orphan | ✅ |
| C-8 | exit_class 映射 | infra→75；metric_invalid/alignment_quality/probe_contract/hard_contract→65；None 回退文本 | ✅ |
| C-9 | fencing | 低 token 抛 `FencingViolation`；`_max_fencing` 下限取 lease fencing；budget 事件复用 active log | ✅ |
| C-10 | 运行时回归 | lease/event_log/runner 50 passed | ✅ |
| C-11 | 新增测试 | 18 passed | ✅ |
| C-12 | B 站演练 | R1/R3/R4/R9 未执行（需部署） | ⏳ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档） |
| step-gate | 5/5 |
| verify-anchor | 全真实（0 硬性） |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch，digest_bound=1） |
| console_gen | 一致 |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |
