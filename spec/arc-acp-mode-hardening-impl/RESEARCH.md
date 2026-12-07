---
id: arc-acp-mode-hardening-impl-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: []
upstream: null
---

# 调研：ACP 模式加固实施（P-319）

## 1. 问题（P-295 登记缺口落地）

P-295 于 2026-12-05 登记 ACP 架构事实 F-1..F-7 与缺口 G-1..G-5，本批按 DESIGN 中的 S-1..S-5 拆解实施。

| ID | 问题 | 证据 |
|---|---|---|
| G-1 | 会话名固定 `researchclaw`，跨 run 复用同一 Agent 上下文 | [config.py](../../researchclaw/config.py#L265)、[acp_client.py](../../researchclaw/llm/acp_client.py#L87) |
| G-2 | `LLMResponse` 无 usage，trace 只记摘要与 model | [client.py](../../researchclaw/llm/client.py#L55-L71)、[llm_trace.py](../../researchclaw/evidence/llm_trace.py#L52-L71) |
| G-3 | `json_mode`/`max_tokens` 被 `chat()` 接受但不转发 | [acp_client.py](../../researchclaw/llm/acp_client.py#L119-L162) |
| G-4 | `cwd` 默认 `.`，工具约束只存在于 warm-up 文本 | [config.py](../../researchclaw/config.py#L262-L267)、[executor.py](../../researchclaw/pipeline/executor.py#L715) |
| G-5 | ACP 下审查复用生成会话，独立性未在健康检查中标注 | [llm/__init__.py](../../researchclaw/llm/__init__.py#L105-L118)、[health.py](../../researchclaw/health.py#L665-L676) |

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 |
|------|------|
| `acpx` 0.23.0（全局 npm） | 标准 ACP 桥；`sessions ensure/new`、`--auth-policy`、`--allowed-tools` |
| `claude` CLI 2.1.337 | 标准 ACP agent 冒烟 |
| 本仓代码 | `ACPClient`、`TracingLLM`、`create_llm_client`、`check_acp_agent` |
| 单测 | `tests/test_p319_acp_hardening.py`（fake transport） |

### 2.2 调研范围

- **时间范围**: 2026-12-07
- **领域**: `llm.provider="acp"` 的调用层加固
- **排除**: Stage 10 生成/探针逻辑（P-290..318 独立收口）、HTTP provider 行为

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| ACP 协议桥接 | `acpx`（npm，已全局安装） | 零 | 本地子进程，无新服务 | 直接复用 |
| Agent 运行 | `claude` CLI（已登录验证） | 零 | 本地 CLI | 直接复用 |
| 结构化输出 | acpx `--format json` / ACP `json_mode` | 中 | 只覆盖 acpx 包装层，不改变 agent 文本输出 | 不采用；改提示词约束 + 既有容错解析 |
| 工具禁用 | acpx `--allowed-tools ""` | 中 | 需每次调用重建会话，破坏跨阶段上下文 | 不采用；提示词约束 + 现有 warm-up |
| 用量计量 | ACP usage（无标准字段） | 高 | 依赖 agent 私有实现 | **自研 best-effort**：字符数/耗时 |

- **自研理由**：ACP 无跨 agent 的 usage 标准，token 不可得；字符数与耗时可在客户端无侵入采集。
- **未采用工具的证据**：`chat()` 的 `json_mode` 从未被转发（P-295 F-2）；acpx 的 `--allowed-tools` 是会话级参数，按调用禁用会丢失持久上下文收益。

## 3. 调研发现

1. 本地 `claude -p "Reply with exactly: ARC_CLI_OK"` 约 23.7s 返回成功，说明 CLI 登录态可用。
2. `acpx --ttl 0 --cwd <tmp> claude sessions new --name arc-p319-manual` 可创建命名会话。
3. 但经 acpx 发起提示调用返回 `[error] RUNTIME: Authentication required`（exit 1）；加 `--auth-policy skip` 同样失败；`ANTHROPIC_API_KEY`、`CLAUDE_CODE_OAUTH_TOKEN`、`ANTHROPIC_AUTH_TOKEN` 均未设置。
4. 结论：acpx 的 ACP 认证与 `claude` CLI 登录态相互独立；本机未配置 ACP 认证，端到端冒烟 **BLOCKED**，不伪造通过。
5. `acpx_command` 允许裸名配置，Windows 下需经 PATH 解析到 `acpx.cmd`；原实现直接返回配置值会 `WinError 2`。
6. Claude CLI 冷启动约 24s，原 `sessions ensure/new` 的 30s 与 warm-up 的 60s 超时过紧。

## 4. 综合分析

| 方案 | 评价 |
|---|---|
| 等待 ACP 认证后再实施 | 代码改动与认证无关，阻塞无收益 |
| 直接复用 acpx 会话级 `--allowed-tools` | 破坏持久上下文，且仍是会话级不是调用级 |
| 客户端采集字符/耗时 + 提示词约束 + run 级会话名（本批） | 零新依赖，单测可覆盖，认证就绪后即可端到端验证 |
| 为 ACP 伪造 token usage | 审计造假，禁止 |

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| R-1 | G-1..G-5 均有代码锚点 |
| R-2 | §2.5 覆盖 acpx/CLI/结构化输出/工具/计量五类 |
| R-3 | 冒烟结果如实记录 BLOCKED 及原因 |
| R-4 | 不引入新进程协议或远程服务 |
