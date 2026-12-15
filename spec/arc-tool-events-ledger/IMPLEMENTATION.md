---
id: arc-tool-events-ledger-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-tool-events-ledger-DESIGN]
upstream: arc-tool-events-ledger-DESIGN
---

# 实施：工具事件账本

> **Spec 步骤**：T1。

## 1. 改动清单

| # | 文件 | 位置 | 内容 |
|---|---|---|---|
| 1 | `researchclaw/pipeline/tool_events.py` | 新增 | `load_events` / `append_event` / `append_tool_calls` + 三个辅助（digest / query / hits）+ 常量 `TOOL_EVENTS_NAME`、`TOOL_EVENTS_LOCK` |
| 2 | `researchclaw/agents/tool_loop.py` | L14-17 | `import time` |
| 3 | 同上 | L42-48 | `ToolCallRecord` 增 `elapsed_ms: float = 0.0` |
| 4 | 同上 | L142-158 | 每次工具调用计时（`time.monotonic()`） |
| 5 | `researchclaw/agents/research_tools.py` | L20-22 | `from pathlib import Path` |
| 6 | 同上 | L306-341 | `collect_research_evidence` 增 `run_dir` 参数并在非空时写账本 |
| 7 | `researchclaw/pipeline/stage_impls/_code_generation.py` | L3217-3225 | Stage 10 调用处传 `run_dir=run_dir` |
| 8 | `tests/test_p361_tool_events.py` | 新增 | 9 例 |

未改动：`steps.jsonl` 语义、`attempt_ledger`、任何门禁与 evidence 语义。

## 2. 关键实现

```python
with exclusive_lock(run_dir / TOOL_EVENTS_LOCK):
    existing = load_events(run_dir)
    payload["seq"] = (int(existing[-1].get("seq") or 0) + 1) if existing else 1
    with safe_join(run_dir, TOOL_EVENTS_NAME).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
```

## 3. 读数

| 项 | 结果 |
|---|---|
| 定向 | `tests/test_p361_tool_events.py` **9 passed**，0.42 s |
| 相关回归 | `test_p313 + test_p358 + test_code_agent + test_p330 + test_p334` **89 passed**，1.75 s |
| 零回归 | `collect_research_evidence` 默认 `run_dir=None` ⇒ 不写账本，调用方行为不变 |
| 依赖 | 零新增第三方依赖 |

测试覆盖：字段齐备、seq 严格单调、**正文不落盘**（哨兵字符串 + digest 变化）、残行丢弃且后续 seq 不被污染、`failed` 与 `hits` 映射、畸形调用降级为 `unknown`、不可写账本被吞掉、缺失账本读空、相同 payload digest 稳定。

## 4. 与 Q-4 的对应

| Q-4 要求 | 落地 |
|---|---|
| 独立文件、per-run、跨阶段 | `<run_dir>/tool_events.jsonl`（不是 stage_dir） |
| append-only | 仅 `"a"` 模式追加 |
| 字段 `seq/tool/query/status/hits/elapsed_ms/result_digest/ts` | 全部落地，逐项有测试 |
| 与 steps.jsonl 共享 seq 单调与摘要口径但不同源 | 复用 `exclusive_lock` 与 digest-only；独立锁文件 |
| 门禁按 `result_digest` 复核 | 账本已提供摘要；读取侧属 B-42 实施批 |

## 5. 回退

删除新增模块、`elapsed_ms` 字段与计时、`run_dir` 参数与三处调用改动、测试文件即可回退；因 `run_dir` 默认 `None`，回退后 Stage 10 行为与之前逐字节一致。
