---
id: arc-stage10-run-frame-DESIGN
type: design
version: 1.1
status: verified
date: 2026-12-01
depends: [arc-stage10-run-frame-RESEARCH]
upstream: arc-stage10-run-frame-RESEARCH
---

# 设计：Stage 10 Run Frame（P-252 / W6）

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | frame 是 events + attempts + stage_events + gate_report 的**纯投影**，按 `(stage, attempt)` 一帧；**以 `EventLog(read_only=True)` 读取——不 mkdir、不截断 torn tail**（复审 D-20：投影绝不改写真值源） | 另写状态机 | event log 已是唯一真值源（G1a I-1） |
| D-2 | 帧字段：schema_version/run_id/stage/attempt/status/exit_class/started_at/ended_at/elapsed_sec/gates/artifacts/evidence_refs/parent_attempt/event_seq_range/stage_events；`stage.retried` 后无终态 → status=`incomplete`（F9：绝不伪造 completed） | 只存状态字符串 | 证据需可复算 |
| D-3 | `frame_digest = sha256(canonical(frame without digest))`；`verify_frame` 重算比对 | 只写不验 | 防篡改/手改 |
| D-4 | `run_frame.json` 为 `{schema_version, frames:[...]}`，同 `(stage,attempt)` upsert，重复构建幂等 | 每帧一个文件 | 一个入口便于 CLI/审计 |
| D-5 | artifacts 仅对 ≤50MB 文件计算 sha256，超限记 `skipped`；evidence_refs 仅列已哈希项 | 全量哈希 | stage-12 产物可达 GB 级 |
| D-6 | `record_gate` 增可选 `attempt`；历史无 attempt 的 gate 归入该 stage 最新 attempt | 假定 gate 已有 attempt | 现状 gate 文件跨 attempt 复用 |
| D-7 | CLI `researchclaw frame build/verify --run-dir --stage [--attempt]` | 只提供 Python API | 运维/审计需要可执行入口 |
| D-8 | Grant 内容哈希作为 W6 尾项，未在本批实现 | 先做 Grant | 依赖帧的产物摘要，且需写路径改造 |

## 2. 接口

```python
# researchclaw/runtime/frame.py
FRAME_NAME = "run_frame.json"
def fold(run_dir, stage, attempt=None) -> dict: ...
def build_frame(run_dir, stage, attempt=None) -> dict: ...
def verify_frame(run_dir, stage, attempt=None) -> bool: ...
```

## 3. 行为

```text
fold(stage, attempt)
  → events（stage/attempt 过滤）
  → attempt record（exit_class/artifacts）
  → stage_events（stage/attempt 过滤）
  → gate_report（attempt 匹配；历史记录归最新 attempt）
  → artifact sha256（≤50MB）
  → frame_digest

build_frame → upsert run_frame.json
verify_frame → 重算并比对 digest
```

## 4. 非目标

- 不实现 Grant 内容哈希；不改变 event log schema/配额；不实现 W3–W5 剩余项。

## 5. 验收

见 [RESEARCH §4](./RESEARCH.md) A-1..A-7；实现见 [IMPLEMENTATION](./IMPLEMENTATION.md)。

## 6. 异构复审修订（v1.1）

| 级 | 发现 | 修订 |
|---|---|---|
| Major | fold 经 `EventLog(...)` 构造会 mkdir 并截断 torn tail——违反纯投影，与活跃写者并发时可能改写真值源 | EventLog 增 `read_only=True`，fold/verify 使用 |
| Major | `record_gate` 支持 attempt 但全部调用点未传——多 attempt 后 attempt-1 帧 gates 恒空 | `_code_generation`/`_execution` 以局部包装注入 `attempt=next_attempt_number(...)` |
| Minor | `stage.retried` 覆盖终态语义含混；目录条目/超限项被剔出 evidence_refs | retried → `incomplete`；evidence_refs 限流决策保持并文档化 |
