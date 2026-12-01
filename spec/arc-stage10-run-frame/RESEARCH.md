---
id: arc-stage10-run-frame-RESEARCH
type: design
version: 1.1
status: verified
date: 2026-12-01
depends: [arc-stage10-remediation-w3-w6-DESIGN]
upstream: arc-stage10-remediation-w3-w6-DESIGN
---

# 调研：Stage 10 Run Frame 实施（P-252 / W6）

> **上游**：P-248 [DESIGN §5](../arc-stage10-remediation-w3-w6/DESIGN.md) 的 W6；P-247 gate_report 与 P-251 attempt/事件已就位。
> **性质**：T1 实施批，含运行时投影、CLI、测试与文档。

## 1. 现状

| 事实 | 证据 |
|---|---|
| `events.jsonl` 已有 `prev_sha256` 链、seq、stage/attempt/fencing、分段与配额 | [event_log.py](../../researchclaw/runtime/event_log.py#L76-L103) |
| `attempts/stage-NN/attempt-K.json` 已记录 exit_class/exit_code/artifacts | [attempt.py](../../researchclaw/runtime/attempt.py#L89-L100) |
| `stage_events.jsonl` 已记录 stage/attempt/plan_sig | [stage_events.py](../../researchclaw/runtime/stage_events.py#L52-L63) |
| `stage-NN/gate_report.json` 已有 gate/status/exit_class，但无 attempt 维度 | [stage10_gates.py](../../researchclaw/pipeline/stage10_gates.py#L67) |
| 无 `run_frame.json`、无 frame digest/verify | 全仓检索 |

## 2. 关键事实

1. event log 是唯一真值源，frame 必须是纯投影；重建不得改变 events。
2. gate_report 无 attempt，需要 `record_gate(attempt=...)` 向后兼容补齐；历史无 attempt 记录归入该 stage 最新 attempt。
3. attempt 的 `artifacts` 是文件名元组；大产物（stage-12 sandbox 可达 GB）不能全量哈希。
4. P-247 的 `StageResult.exit_class` 已写入 attempt 记录，frame 可直接读取。
5. event_log 的分段/配额已存在，frame 不新增事件类型。

## 3. 非目标

- 不实现 Grant 内容哈希（P2 尾项，需写路径改造）。
- 不改变 event log schema、配额或滚动策略。
- 不实现 W3/W4/W5 的剩余部分。

## 4. 验收

| ID | 判据 |
|---|---|
| A-1 | `fold(stage, attempt)` 输出 status/exit_class/gates/artifacts/evidence_refs/event_seq_range；`retried` 后无终态 → status=`incomplete`；投影为只读（不 mkdir/不截断 events） |
| A-2 | `frame_digest` 可复算；连续构建幂等；`run_frame.json` 不重复帧 |
| A-3 | 手改 events 后 `verify_frame` 返回 False |
| A-4 | 历史 gate（无 attempt）只进入最新 attempt 帧 |
| A-5 | artifacts 仅对 ≤50MB 文件计算 sha256，超限记 skipped |
| A-6 | `python -m researchclaw frame verify --run-dir ... --stage ...` 可用 |
| A-7 | 既有 event_log/attempt/gate 测试不回归 |
