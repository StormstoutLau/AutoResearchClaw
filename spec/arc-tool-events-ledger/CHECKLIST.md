---
id: arc-tool-events-ledger-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-16
depends: [arc-tool-events-ledger-IMPLEMENTATION]
upstream: arc-tool-events-ledger-IMPLEMENTATION
---

# 验收清单：工具事件账本

> **Spec 步骤**：T1。逐项绑定 E1 证据。

## 1. Q-4 验收

| # | 验收项 | 证据 | 结论 |
|---|---|---|---|
| C-1 | 独立文件且位于 run 级（跨阶段） | `TOOL_EVENTS_NAME`；`_code_generation.py` 传 `run_dir` | ✅ |
| C-2 | append-only | 仅 `open("a")`；`test_seq_is_strictly_monotonic` | ✅ |
| C-3 | 八字段齐备 | `test_append_records_required_fields` | ✅ |
| C-4 | `seq` 严格单调（锁内计算） | `test_seq_is_strictly_monotonic` | ✅ |
| C-5 | `result_digest` 存在且对同 payload 稳定、对不同 payload 变化 | `test_digest_is_stable_for_equal_payloads`、`test_result_body_is_never_persisted` | ✅ |
| C-6 | **正文不落盘** | `test_result_body_is_never_persisted`（哨兵字符串不出现在文件中） | ✅ |
| C-7 | 残行丢弃且不污染后续 seq | `test_torn_tail_is_dropped` | ✅ |
| C-8 | `failed` 与 `hits` 正确映射 | `test_append_tool_calls_maps_failure_and_hits` | ✅ |
| C-9 | 畸形调用降级不抛 | `test_malformed_call_is_recorded_not_crashing` | ✅ |
| C-10 | 账本不可写不中断管线 | `test_unwritable_ledger_is_swallowed` | ✅ |
| C-11 | 零回归：`run_dir=None` 不写账本 | `collect_research_evidence` 默认参数；89 passed 回归 | ✅ |
| C-12 | 与 `steps.jsonl` 独立（不同文件、不同锁、不同粒度） | `TOOL_EVENTS_LOCK` 独立；DESIGN §2 | ✅ |

## 2. 测试与运行

| 项 | 读数 |
|---|---|
| 定向 | 9 passed（0.42 s） |
| 相关回归 | `test_p313 + test_p358 + test_code_agent + test_p330 + test_p334` **89 passed**（1.75 s） |
| 依赖 | 零新增第三方依赖 |

## 3. 未覆盖与后续

| # | 事项 | 处置 |
|---|---|---|
| O-1 | 无门禁读取账本（M-2 的 `result_digest` 复核） | 属 B-42 实施批；本批只交付载体 |
| O-2 | 未做保留期 / 归档策略 | 账本随 run 目录生命周期管理；Q9 保留期只覆盖事件日志 |
| O-3 | `elapsed_ms` 不含 LLM 决策时间 | 明确口径为「工具调用耗时」；模型延迟在 cost/attempt 账本 |
| O-4 | 未做跨 run 聚合视图 | 若需统计「哪些工具常失败」，可另开只读聚合批 |
| O-5 | `_code_generation.py` 之外的工具调用点（如未来 Stage 02–09）尚未接线 | 当前唯一工具循环调用点即 Stage 10；新增调用点须同步传 `run_dir` |

## 4. 回退确认

删除新增模块与测试、移除 `elapsed_ms` 与计时、撤销 `run_dir` 参数及三处调用改动即可回退；默认 `None` 保证回退后行为一致。
