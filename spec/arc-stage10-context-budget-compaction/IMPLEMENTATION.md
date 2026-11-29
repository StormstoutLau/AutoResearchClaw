---
id: arc-stage10-context-budget-compaction-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-11-30
depends: [arc-stage10-context-budget-compaction-DESIGN]
upstream: arc-stage10-context-budget-compaction-DESIGN
---

# 实施：长上下文预算与压缩（P-239）

## 1. 本批交付

**零代码改动。** 交付物只有调研与设计文档：

| 文件 | 内容 |
|---|---|
| [RESEARCH.md](./RESEARCH.md) | 22 项外部来源、11 项本地事实、W-1..W-7 范围、5 个探针 |
| [DESIGN.md](./DESIGN.md) | D-1..D-8 裁决、接口草案、探针门槛、非目标 |
| [CHECKLIST.md](./CHECKLIST.md) | 来源/事实/范围/边界逐条核验 |

## 2. 为什么先不实现

用户明确要求"先不实现，出调研文档"。此外，设计里有两个前提必须先测：

1. B 端点是否稳定接受 65,536 输出（入口文件已用，但只有单文件证据，L-5）；
2. 1M 输入在 B 站的实际延迟/显存边界（L-1 只是标称）。

在这两项没有读数前改默认预算，会把"输出截断"换成"超时/长输出质量下降"。

## 3. 未来落点（供下一批）

| 工作项 | 预计文件 | 依赖 |
|---|---|---|
| W-1 限额注册表 | `researchclaw/llm/limits.py`（新）、`client.py` | 无 |
| W-2 输出阶梯 | `code_agent.py`（L633、L1400、L2093 三处收敛） | W-1 |
| W-3 输入预算 | `code_agent.py`（`_format_files` 与 prompt 组装） | W-1 |
| W-4 尝试摘要 | `code_agent.py`、`repair_trace.py` | W-3 |
| W-5 调用遥测 | `llm/client.py`、stage 报告 | W-1 |
| W-6 依赖签名图 | `codegen_evidence.py`（复用 `_top_level_spans`） | W-3 |
| W-7 恢复快照 | checkpoint/lease 现有链路 | W-4 |

## 4. 探针执行计划（下一批）

```text
A1/A2: 从 P-238 现场日志取同一蓝图/模块 prompt，离线重放 3 次
B1:    固定同一修复输入，仅改 140k/250k/400k 字符预算
C1:    构造 5 轮失败历史，比较全量 vs 摘要+最近 2 轮
D1:    同一依赖文件放头/中/尾，检查引用正确率
E1:    100k/300k/600k 输入的单调用延迟与资源
```

采集项：`prompt_tokens / completion_tokens / finish_reason / max_tokens / latency / parse_ok`。

## 5. 验证

- 文档门禁：dc、step-gate、verify-anchor、backflow、step_enforce、console、repo-stats、pre-commit。
- 代码回归：本批无代码改动，不需要新增测试；既有 4303 passed 基线不受影响。
- 结论边界：所有"应当"都标为待探针验证，不写成既成事实。
