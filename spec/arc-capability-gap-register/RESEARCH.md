---
id: arc-capability-gap-register-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: []
upstream: null
---

# 调研：ARC 能力现状与缺口登记（P-305）

## 1. 目的与范围

本批为零代码登记批：把 2026-12-06/07 两轮实测（p300/p301/p303/p304）发现的缺口，与此前已调研、已立项但未执行的批次（P-295 等）合并成一张可执行的缺口表。每条缺口必须有证据、影响与后续批次归属。

## 2. 能力现状（已生效）

| 能力 | 状态 | 证据 |
|---|---|---|
| 静态契约门禁（语法/符号/导入/数据入口/调用点/入口） | 已实现 | `_new_contract_issues`、`entrypoint_issues`、`call_site_issues` |
| 确定性修复前置（UnboundLocalError） | 已实现并实测 | p304 `Deterministic repair applied (2 fix(es))` |
| 调用点 arity 拦截 | 已实现并实测 | p304 `[call_site] [main.py] _history_dict() called with 1 positional ...` |
| 检索查询归一化与回退 | 已实现并实测 | p304 `2 repos / 9 patterns`（p301 为 0/0） |
| 跨 run 契约规则注入 | 已实现 | `_cross_run_contract_rules`，B 站 18 条 Stage 10 lessons |
| MCP server 出站（6 工具） | 已实现 | `researchclaw/mcp/server.py` |

## 3. 缺口表

### A. 调研与外部知识

| ID | 缺口 | 证据 | 影响 |
|---|---|---|---|
| A-1 | 无 tool calling：`LLMClient.chat()` 无 `tools`/`tool_calls` | [client.py](../../researchclaw/llm/client.py#L332-L375) | agent 不能自主决定调工具 |
| A-2 | MCP 入站未接线：`mcp.external_servers` 无消费者 | [config.py](../../researchclaw/config.py#L953-L960) | 无法接外部检索服务 |
| A-3 | 社区检索是固定流程，模型只生成查询串 | [agent.py](../../researchclaw/agents/code_searcher/agent.py#L176-L243) | 不能追问、不能换源 |
| A-4 | GitHub token 未配置（可选增强，非必须） | p304 日志 `code_search_skipped_no_token` | 代码级搜索不可用 |
| A-5 | 无依赖源码检索（site-packages grep） | P-302 分析 §7.5 P1 | 第三方 API 用法无确定性证据 |
| A-6 | 无文档抓取 / Web 搜索 | P-302 分析 §7.5 P2/P3 | 只能靠模型记忆 |
| A-7 | 无调研证据门禁（`research_evidence.json`） | 早期分析 §3 路径 B | 「未调研就写」不可拦截 |

### B. 错误学习

| ID | 缺口 | 证据 | 影响 |
|---|---|---|---|
| B-1 | lessons 只在 run 正常结束时写入 | [runner.py](../../researchclaw/pipeline/runner.py#L1506-L1513) | 被中止的 p300/p301/p303 新失败未落盘 |
| B-2 | lessons 粒度粗（仅 300 字错误串） | [evolution.py](../../researchclaw/evolution.py#L197-L208) | 无法定位文件/符号/门禁 |
| B-3 | CodeAgent 不读本 run 的 overlay | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2495) | 同 run 内发现不进入下一轮提示 |
| B-4 | 新 run 复制 baseline 导致 lessons 重复继承 | B 站各 run 均 33 行、18 条 Stage 10 | 注入内容陈旧且重复 |

### C. 修复与契约（P-303/P-304 余项）

| ID | 缺口 | 证据 | 影响 |
|---|---|---|---|
| C-1 | 编辑格式未按文件规模/模型能力分级（M2） | P-303 分析 §四 M2 | 弱模型继续用 `@@EDIT` 修小函数 |
| C-2 | 修复元规则未实现（M5：必须有新诊断、回滚） | P-303 分析 §四 M5 | 越修越坏时只能停止，不能回退 |
| C-3 | 被拒后的恢复路径缺失 | p304 `entrypoint candidate rejected ... keeping the previous main.py`；`large symbol repair ... truncated_after_escalation` | 拦截成功但状态回退到无效 |
| C-4 | 调用点检查仅覆盖 `from x import f` / `import x; x.f()` | `call_site_issues` 边界 | `self.f()`、动态调用不覆盖 |

### D. 编排与并发

| ID | 缺口 | 证据 | 影响 |
|---|---|---|---|
| D-1 | subagent 全串行，无并发/预算/去重 | `BenchmarkOrchestrator.orchestrate` | 调研无法并行，单轮时长 1–2 小时 |
| D-2 | P-295 ACP 专项 S-1..S-5 未执行 | [PROGRESS P-295](../../docs/PROGRESS.md) | ACP 模式五个风险缺口仍在 |

## 4. 外部证据

- Huang et al., ICLR 2024, arXiv:2310.01798：无外部反馈的自我纠错会退化 → 对应 B-1/B-2/B-3 的证据基础。
- Xia et al., arXiv:2407.01489（Agentless）：定位→修复→验证优于自由 agent → 对应 C-2 的流程约束。
- Aider 基准：弱模型 whole file 46% vs diff 30% → 对应 C-1。
- PyTy（ICSE 2024, DOI:10.1145/3597503.3639184）：静态分析驱动修复 + 机械验证 → A-7/C-2。
- CrossCodeEval（NeurIPS 2023 D&B, arXiv:2310.11248）：跨文件上下文缺失是系统性失败 → C-4。

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| A-1 | 每条缺口有代码/日志证据 |
| A-2 | P-295 与 P-301/P-302/P-303 的未执行项全部登记 |
| A-3 | 缺口表可直接映射到后续批次 |
