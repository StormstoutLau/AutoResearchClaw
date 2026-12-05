---
id: arc-acp-mode-hardening-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: [arc-acp-mode-hardening-RESEARCH]
upstream: arc-acp-mode-hardening-RESEARCH
---

# 设计：ACP 模式专项（P-295）

## 1. 决策

| ID | 决策 | 备选 | 建议理由 |
|---|---|---|---|
| D-295-1 | 会话名按 run 隔离：`<session_name>-<run_id 短哈希>`，由执行器创建客户端时注入；保留 `llm.acp.session_name` 作为前缀 | 继续固定 `researchclaw` | 避免跨 run 上下文污染；不破坏显式复用会话的用法 |
| D-295-2 | 增加 best-effort 用量记录：prompt/response 字符数与耗时写入 `llm_calls.jsonl`，不伪造 token | 保持零计量 | 让预算与审计至少可观测；字段缺失可用 |
| D-295-3 | 在 ACP 提示词组装时显式注入输出约束（JSON schema 说明、长度上限），并保留后置容错解析 | 仅依赖 json_mode | `json_mode` 不生效；显式约束可降低解析失败 |
| D-295-4 | 工具策略 fail-closed：warm-up 之外，在 prompt 中重复约束；`cwd` 默认改为 run 目录而非 `.`，并在文档中声明 approve-all 风险 | 仅保留 warm-up | 降低 Agent 违约写工作目录的概率 |
| D-295-5 | 独立审查缺口保持现状并在文档/健康检查中标注 `independent=false` 语义 | 为 ACP 伪造独立 reviewer | 同一会话自评不等于独立证据，诚实标注 |

## 2. 范围

1. 会话隔离（G-1）。
2. 用量可观测（G-2）。
3. 结构化输出与长度约束（G-3）。
4. 工具与 cwd 风险控制（G-4）。
5. 独立性语义显式化（G-5）。

## 3. 实施拆解（后续批次）

| 子项 | 目标文件 | 变更 |
|---|---|---|
| S-1 | `llm/acp_client.py`、`pipeline/executor.py` | 会话名注入与解析 |
| S-2 | `llm/acp_client.py`、`evidence/llm_trace.py` | 字符数/耗时字段 |
| S-3 | `pipeline/_helpers.py` 或 `llm/acp_client.py` | ACP 输出约束提示 |
| S-4 | `config.py`、`llm/acp_client.py` | `cwd` 默认值与会话级约束 |
| S-5 | `health.py`、`pipeline/review_service.py` | 独立性标注 |

## 4. 非目标

- 不改 Stage 10 生成/探针逻辑（P-290~294 已独立收口）。
- 不改变 HTTP provider 的任何行为。

## 5. 验收（登记层）

见 [CHECKLIST](./CHECKLIST.md)。
