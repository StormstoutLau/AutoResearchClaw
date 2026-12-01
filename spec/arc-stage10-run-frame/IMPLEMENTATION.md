---
id: arc-stage10-run-frame-IMPLEMENTATION
type: design
version: 1.1
status: verified
date: 2026-12-01
depends: [arc-stage10-run-frame-DESIGN]
upstream: arc-stage10-run-frame-DESIGN
---

# 实施：Stage 10 Run Frame（P-252 / W6）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/runtime/frame.py` | `fold`/`build_frame`/`verify_frame`/`FRAME_NAME`；纯投影与 digest |
| `researchclaw/pipeline/stage10_gates.py` | `record_gate` 增可选 `attempt`（向后兼容） |
| `researchclaw/cli.py` | `researchclaw frame build/verify` 子命令 |
| `tests/test_run_frame.py` | 4 例：fold 字段、幂等、verify 检出变更、历史 gate 归属 |

## 2. 实现要点

- **事件**：`EventLog.read_all()` 按 stage 过滤，attempt 为 None 的事件也纳入该 stage 的帧。
- **attempt**：`read_attempt` 优先；`attempt` 缺省取 `latest_attempt` 的编号。
- **gate**：`record_gate(attempt=...)` 新记录带 attempt；无 attempt 的历史记录只归入最新 attempt 帧。
- **artifacts**：路径相对 stage 目录解析；≤50MB 计算 sha256，否则 `skipped`；`evidence_refs` 只列已哈希项。
- **digest**：`canonical_json` 去除 `frame_digest` 后 sha256；`build_frame` 同 `(stage,attempt)` upsert，重复构建幂等。
- **复审修订（v1.1）**：fold/verify 改用 `EventLog(read_only=True)`（不 mkdir/不截断 torn tail）；`stage.retried` → status=`incomplete`；`_code_generation`/`_execution` 的 record_gate 经局部包装注入 `attempt=next_attempt_number(...)`；新增 attempt 归属与 incomplete 回归测试。
- **CLI**：`frame build` 输出帧 JSON；`frame verify` 返回 0/1。

## 3. 测试

- `tests/test_run_frame.py`：4 passed。
- 相关回归：`test_stage10_gates.py`、`test_runner_events.py` 合 **15 passed**。
- CLI smoke：`python -m researchclaw frame --help` / `frame verify --help` 正常。

## 4. 边界

- Grant 内容哈希（D-W6-5）未实现，留作后续尾项。
- `elapsed_sec` 暂为 None（事件无统一耗时字段）；status 取 stage.completed/failed/retried 事件。
- frame 构建不改变 events；verify 对 event log 被截断/滚动的情况返回重算差异，而非假通过。
