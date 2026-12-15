---
id: arc-tool-events-ledger-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-tool-events-ledger-RESEARCH]
upstream: arc-tool-events-ledger-RESEARCH
---

# 设计：工具事件账本

> **Spec 步骤**：T1。依据 [RESEARCH](RESEARCH.md) §3 的字段口径与 §2 的可复用模式。

## 1. 模块边界

`researchclaw/pipeline/tool_events.py`：

| 函数 | 职责 |
|---|---|
| `load_events(run_dir)` | 读账本；尾部残行丢弃（崩溃半写），不抛 |
| `append_event(run_dir, *, tool, query, status, hits, elapsed_ms, result, result_digest, ts)` | 锁内计算 `seq` 并 append + flush + fsync；返回记录 |
| `append_tool_calls(run_dir, calls, *, ts=None)` | 把 `ToolCallRecord` 形态对象逐条落盘；**任何异常都吞掉**（审计是建议性的） |

辅助：`_digest(payload)`（键排序 sha256）、`_query_of(arguments)`（按 `query/q/doi/url/topic` 优先级取首个非空串，否则参数 JSON 截断 200 字）、`_hits_of(result)`（六类数组键取长度）。

## 2. 与 step_journal 的关系

| 维度 | step_journal | tool_events |
|---|---|---|
| 粒度 | 阶段步骤 | 单次工具调用 |
| 路径 | `<stage_dir>/steps.jsonl` | `<run_dir>/tool_events.jsonl`（**跨阶段**） |
| 复用 | append-only / seq 单调 / 排他锁 / fsync / digest-only | 同（`exclusive_lock` + 独立 `.tool_events.lock`） |
| 差异 | 只有 `status=="done"` 可复用 | **全部可回放**（审计不筛状态） |

## 3. 接线（最小面）

| # | 位置 | 改动 |
|---|---|---|
| 1 | `tool_loop.py` L42-48 | `ToolCallRecord` 增 `elapsed_ms: float = 0.0` |
| 2 | `tool_loop.py` L142-158 | 每次调用用 `time.monotonic()` 计时并写入记录 |
| 3 | `research_tools.collect_research_evidence` | 新增可选 `run_dir: Path \| None = None`；非空时调 `append_tool_calls(run_dir, result.calls)`，异常只记 debug |
| 4 | `_code_generation.py` L3217-3225 | Stage 10 调用处传 `run_dir=run_dir` |

默认 `run_dir=None` ⇒ 行为与之前完全一致（零回归）。

## 4. 不变式

- I-1 append-only + `seq` 严格单调（锁内读末行 + 1）。
- I-2 只存 digest，不存工具返回正文（测试用哨兵字符串断言）。
- I-3 审计失败不得中断管线（`append_tool_calls` 整体 try/except）。
- I-4 畸形调用降级为 `tool=unknown` / `status=failed`，不抛。

## 5. 风险

| 风险 | 缓解 |
|---|---|
| 账本增长无界 | 每次 run 独立文件，随 run 目录生命周期管理；不做跨 run 聚合 |
| 并发写同一 run | 排他锁 + 锁内重算 seq（同 step_journal 已验证模式） |
| `elapsed_ms` 只覆盖工具执行、不含 LLM 决策时间 | 明确口径：本字段是**工具调用**耗时，模型延迟在 cost/attempt 账本中 |
| 门禁尚未消费账本 | 本批只交付载体；M-2 的读取属 B-42 实施批 |
