---
id: arc-stage10-reliability-drills-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-reliability-drills-RESEARCH]
upstream: arc-stage10-reliability-drills-RESEARCH
---

# 设计：B 站可靠性演练 R1/R3/R4/R9（P-255 / R-253b）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 新增独立 `tools/reliability_drill/run_drills.py`，每项演练使用独立 `run_dir` | 复用生产 run 目录 | 避免污染真实 run；每项可独立复跑 |
| D-2 | R1 用 `subprocess` 起子进程持有 lease，父进程读 lease.pid 后 `SIGKILL`，再 `reconcile_orphans` | 仅在进程内伪造过期 lease | 真实覆盖“被杀死”路径，且能验证 PID 不再活 |
| D-3 | R1 幂等判据读 `orphans.json` 条数，不依赖 `reconcile_orphans` 返回值 | 断言返回 `[]` | 该函数恒返回当次记录；重复调用不追加才是幂等语义 |
| D-4 | R3 对存活 PID 的 lease 篡改 `pid_start_time` | 真等 PID 复用 | PID 复用不可控，身份不匹配是同一判据的最小充分模拟 |
| D-5 | R4 用 `go` 文件屏障让两个子进程同时 `acquire`；winner 写 ready proof 并持锁 3s | 顺序 acquire | 顺序无法覆盖并发竞争与 LeaseBusy |
| D-6 | R4 在 winner 释放后再 acquire，期望 fencing=2 | 只验证单次 acquire | 覆盖“接管后 fencing 单调” |
| D-7 | R9 同时覆盖健康 effect 与毒 effect（副作用后抛异常） | 只测健康路径 | 毒 effect 终态化是防重放的关键 |
| D-8 | 报告为 JSON（schema/host/python/work_dir/results/ok） | 只打印日志 | 证据可机读、可归档 |

## 2. 接口

```python
# tools/reliability_drill/run_drills.py
def drill_r1(work: Path) -> dict: ...
def drill_r3(work: Path) -> dict: ...
def drill_r4(work: Path) -> dict: ...
def drill_r9(work: Path) -> dict: ...
def main(argv=None) -> int: ...

# CLI
# --work-dir <dir>   scratch 根目录
# --json-out <path>  证据落盘
```

## 3. 数据流

```text
work/r1: child(acquire+sleep) → SIGKILL → reconcile×2 → orphans.json
work/r3: acquire → 篡改 pid_start_time → is_lease_live → reconcile
work/r4: child A/B wait(go) → acquire → winner ready/ sleep / release → third acquire
work/r9: EventLog → enqueue → run_pending×2 → enqueue poison → run_pending×2
```

## 4. 非目标

- 不改变 lease/orphan/ready/outbox 生产代码。
- 不执行完整 Stage 10；不做 LLM 调用。

## 5. 验收

见 [RESEARCH §4](./RESEARCH.md) A-1..A-5。
