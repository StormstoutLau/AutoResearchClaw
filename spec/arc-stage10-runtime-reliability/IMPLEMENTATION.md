---
id: arc-stage10-runtime-reliability-IMPLEMENTATION
type: design
version: 1.1
status: verified
date: 2026-12-01
depends: [arc-stage10-runtime-reliability-DESIGN]
upstream: arc-stage10-runtime-reliability-DESIGN
---

# 实施：B 站运行可靠性（P-251 / W5）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/runtime/lease.py` | `Lease.boot_id/pid_start_time`；`boot_identity`；`is_lease_live`；acquire/renew/release 保留身份 |
| `researchclaw/runtime/supervisor.py` | `_clear_stale_lease` 改用 `is_lease_live` |
| `researchclaw/runtime/ready.py` | `ready.json` 写入/读取 |
| `researchclaw/runtime/orphan.py` | `reconcile_orphans` + `orphans.json`（幂等去重） |
| `researchclaw/runtime/exit_codes.py` | `classify_result`；`classify_results` 消费 exit_class |
| `researchclaw/runtime/event_log.py` | `FencingViolation` + `_max_fencing` 低 token 拒绝 |
| `researchclaw/pipeline/runner.py` | `_runtime_begin` 先 reconcile 后 acquire，并写 ready proof |
| `tests/test_runtime_reliability.py` | 18 例：身份/判活/ready/orphan/exit_class/fencing |

## 2. 实现要点

- **身份**：Linux `boot_id` + `/proc/<pid>/stat` index 19（第 22 字段）；Windows `GetTickCount64` + `GetProcessTimes`。
- **判活**：`is_lease_live` 严格检查 released/过期/PID；身份双方都有才比对，缺失回退 PID。
- **ready**：worker 在 `_runtime_begin` acquire 成功后写 `ready.json`（stage=0 表示 run 级就绪）。
- **orphan**：`_runtime_begin` 在 acquire 前扫描；过期/身份不匹配写 `orphans.json`，按 `(pid, fencing, expires_at)` 去重，不改 StageStatus。
- **exit class**：`classify_result` 映射 infra/server/capacity→75，quality/contract→65，config→78，revoked→77，paused→85；None/unknown 回退文本（默认 75）。
- **fencing**：EventLog 维护 `_max_fencing`，append 低 token 抛 `FencingViolation`；初始化时下限取 lease.json 的 fencing；`llm/client` budget 事件复用 worker 的 active EventLog（回退读 lease fencing 构造）。
- **复审修订（v1.1）**：新增 `test_lease_fencing_is_the_floor` 回归；已知限制顺延——Windows boot epoch 时钟敏感、orphan 无 resolved 清理、`classify_result` AttemptRecord 二级空转、ready attempt 硬编码。

## 3. 测试

- `tests/test_runtime_reliability.py`：18 passed。
- 既有运行时回归：`test_lease.py`、`test_event_log.py`、`test_runner_events.py` 合 **50 passed**。
- 覆盖：身份记录、死 PID/释放 lease 不 live、ready 往返、orphan 幂等、exit_class 映射、fencing 拒绝。

## 4. 边界

- B 站演练 R1/R3/R4/R9（kill -9、PID 复用、并发部署、pending effect）未执行——需部署环境；本地仅单测覆盖。
- `outbox.run_pending` 的启动接线未绑定具体 effect handler；现有 effect 种类为空，留待 W6/后续。
- 未改变 lease TTL、fencing 单调语义；`ready_proof`/`orphan_state` 未加独立开关，遵循「默认记录、不改变状态」。
