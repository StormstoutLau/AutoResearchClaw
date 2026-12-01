---
id: arc-stage10-runtime-reliability-DESIGN
type: design
version: 1.1
status: verified
date: 2026-12-01
depends: [arc-stage10-runtime-reliability-RESEARCH]
upstream: arc-stage10-runtime-reliability-RESEARCH
---

# 设计：B 站运行可靠性（P-251 / W5）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | `Lease` 增 `boot_id`/`pid_start_time`（默认空），acquire/renew/release 全程保留 | 继续只存 PID | PID 复用会把新进程误判为旧 worker |
| D-2 | `boot_identity(pid)`：Linux 读 `/proc/sys/kernel/random/boot_id` + stat 第 22 字段（按最后 `)` 切分）；Windows 用 `GetTickCount64` 推 boot epoch + `GetProcessTimes` 创建时间 | 统一用 psutil | 避免新增依赖；ctypes 与现有 `is_pid_alive` 同法 |
| D-3 | `is_lease_live`：released/过期 → False；PID 死 → False；身份任一侧缺失 → 回退 PID；双方都有且不匹配 → False | 只看 PID | 身份不可证时 fail-safe |
| D-4 | `ready.json` 由 worker 在 `_runtime_begin` acquire 成功后写；supervisor/部署只读；不改变 acquire 的过期接管语义 | 端口通即就绪；或改 acquire 等 ready | ready 是健康信号，不是锁条件 |
| D-5 | `reconcile_orphans` 读 lease，非 live 则写 `orphans.json`（按 pid/fencing/expires_at 去重）；`_runtime_begin` 在 acquire 前调用 | 改写 StageStatus 为 orphaned | orphaned ≠ failed（P-246 D-12） |
| D-6 | `classify_result`：exit_class 精确映射 → 文本回退；`classify_results` 用其分类 | 继续只看最后一条 error 文本 | P-247 已有可机读分类 |
| D-7 | EventLog 记录 `_max_fencing`，append 时低 token 抛 `FencingViolation`；**`_max_fencing` 下限取 lease.json 的 fencing**（跨进程接管后旧写者低 token 被拒）；budget 事件复用 worker 的 active EventLog，避免第二实例 seq/链分叉 | 不改 EventLog，靠调用方自觉 | 写路径必须有唯一校验点（复审 C-14） |
| D-8 | pending ops 复用 `outbox.run_pending`；本批只登记启动顺序（reconcile → outbox → resume），不新增队列 | 新建 pending_ops 文件 | outbox 已是 event-log 派生队列 |

## 2. 接口

```python
# researchclaw/runtime/lease.py
def boot_identity(pid: int) -> tuple[str, str]: ...
def is_lease_live(lease: Lease, *, now=None) -> bool: ...

# researchclaw/runtime/ready.py
def write_ready_proof(run_dir, *, stage=0, attempt=1) -> dict: ...
def read_ready_proof(run_dir) -> dict | None: ...

# researchclaw/runtime/orphan.py
def reconcile_orphans(run_dir, *, now=None) -> list[dict]: ...

# researchclaw/runtime/exit_codes.py
def classify_result(result) -> ExitClass: ...
```

## 3. 行为

```text
_runtime_begin
  → reconcile_orphans(run_dir)      # 过期/身份不匹配 → orphans.json
  → acquire()                        # fencing 单调
  → write_ready_proof()              # ready.json
  → EventLog(fencing=lease.fencing)

低 token 写入 → FencingViolation
failed stage → exit_class → 75/65/78/77/85
```

## 4. 非目标

- 不做 B 站演练；不实现 W3/W4/W6；不改变 TTL/fencing 语义。

## 5. 验收

见 [RESEARCH §4](./RESEARCH.md) A-1..A-7；实现见 [IMPLEMENTATION](./IMPLEMENTATION.md)。

## 6. 异构复审修订（v1.1）

| 级 | 发现 | 修订 |
|---|---|---|
| Major | `_max_fencing` 只看构造参数——跨进程接管后旧写者低 token 不被拒；`llm/client` budget 事件以 fencing=0 构造第二实例，与 worker 实例 seq/链分叉 | EventLog 初始化读 lease fencing 作下限；budget 事件复用 `_ACTIVE_EVENT_LOGS`（回退读 lease fencing） |
| Minor | Windows boot epoch 用 GetTickCount64 推算对时钟跳变敏感；orphan 无 resolved 标记；`classify_result` 的 AttemptRecord 二级空转；ready attempt 硬编码 | 顺延记录；文档标注为已知限制 |
