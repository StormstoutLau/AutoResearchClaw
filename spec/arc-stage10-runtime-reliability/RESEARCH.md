---
id: arc-stage10-runtime-reliability-RESEARCH
type: design
version: 1.1
status: verified
date: 2026-12-01
depends: [arc-stage10-remediation-w3-w6-DESIGN]
upstream: arc-stage10-remediation-w3-w6-DESIGN
---

# 调研：B 站运行可靠性实施（P-251 / W5）

> **上游**：P-248 [DESIGN §4](../arc-stage10-remediation-w3-w6/DESIGN.md) 的 W5；P-247 已提供 `StageResult.exit_class`。
> **性质**：T1 实施批；本地代码与单测完成，B 站演练待部署。

## 1. 现状

| 事实 | 证据 |
|---|---|
| lease 字段 `owner/pid/acquired_at/expires_at/fencing/released`，判活仅 `is_pid_alive(pid)` | [lease.py](../../researchclaw/runtime/lease.py#L38) |
| supervisor `_clear_stale_lease` 在过期或 PID 死时直接回收，无身份校验 | [supervisor.py](../../researchclaw/runtime/supervisor.py#L104) |
| `classify_error` 按错误文本匹配；`classify_results` 未消费 `StageResult.exit_class` | [exit_codes.py](../../researchclaw/runtime/exit_codes.py#L53) |
| EventLog 有 `fencing` 字段但不校验低 token；`check_fencing` 全仓零调用 | [event_log.py](../../researchclaw/runtime/event_log.py#L320)；[lease.py](../../researchclaw/runtime/lease.py#L343) |
| outbox `run_pending` 已存在，幂等 key 可用 | [outbox.py](../../researchclaw/runtime/outbox.py#L71) |
| 无 `ready.json`、无 `orphans.json`/orphaned 派生 | 全仓检索 |

## 2. 关键事实

1. `/proc/<pid>/stat` 的 starttime 是第 22 字段；`comm` 可能含空格/括号，必须按最后一个 `)` 切分（切分后 index 19）。
2. Windows 可用 `OpenProcess + GetProcessTimes` 取创建时间；与现有 `is_pid_alive` 同法。
3. 身份不可得时必须按「不确定」处理：`is_lease_live` 回退 PID 判活，不回收。
4. `ready.json` 由 worker 在 acquire 成功后写；supervisor/部署脚本只读，不改 acquire 接管语义。
5. orphan 是派生状态，写 `orphans.json`，不改写 `StageStatus`。
6. `StageResult.exit_class` 值集：infra/server/capacity、alignment_quality、probe_contract、metric_invalid、hard_contract、policy_denied（预留）。

## 3. 非目标

- 不做 B 站 R1/R3/R4/R9 演练（需部署）。
- 不实现 W3/W4/W6；不改变 lease TTL/fencing 单调语义。
- 不新建 pending_ops 队列；复用 outbox。

## 4. 验收

| ID | 判据 |
|---|---|
| A-1 | lease 记录 `boot_id/pid_start_time`；`is_lease_live` 在身份不匹配时返回 False，身份不可得时 fail-safe |
| A-2 | supervisor 回收前使用 `is_lease_live`，不再只看 PID |
| A-3 | `ready.json` 可写可读，含 boot_id/pid/stage/attempt/ready_at |
| A-4 | 过期/身份不匹配 lease 生成一条 `orphans.json` 记录，重复调用幂等，不改 StageStatus |
| A-5 | `classify_result` 优先消费 exit_class；None 回退文本；`classify_results` 用其分类 |
| A-6 | EventLog 低 fencing token 写入抛 `FencingViolation`，默认 token 不受影响 |
| A-7 | 现有 lease/event_log/runner 测试不回归 |
