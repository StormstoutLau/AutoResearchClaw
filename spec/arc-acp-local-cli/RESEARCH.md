---
id: arc-acp-local-cli-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: []
upstream: null
---

# 调研：主控站 ACP 调用本机 Claude Code CLI（P-324）

## 1. 问题（P-322 收口口径修正）

| ID | 问题 | 证据 |
|---|---|---|
| Q-1 | P-322 结论“本机未配置凭据”不完整：本机 Claude Code 已通过本地代理可用 | `~/.claude/settings.json` 的 env：`ANTHROPIC_BASE_URL=http://127.0.0.1:15721`、`ANTHROPIC_AUTH_TOKEN=PROXY_MANAGED`；端口 15721 监听中 |
| Q-2 | acpx 启动 Claude 适配器时只加载 `project`/`local` 设置，不读用户级 settings | `acpx --format json` 的 `session/resume` 参数：`_meta.claudeCode.options.settingSources=["project","local"]`（acpx 0.23.0） |
| Q-3 | ResearchClaw 从未把环境变量传给 acpx 子进程 | [acp_client.py](../../researchclaw/llm/acp_client.py) 的 `subprocess.run`/`Popen` 均无 `env=` |
| Q-4 | `strip_thinking_tags` 把 thinking 后的单行答案一并删除 | 实机原始输出 `[thinking] ... Simple.\nARC_ACP_OK\n\n[done] end_turn\n` 被处理为空串，doctor 报 `unexpected output: ''` |
| Q-5 | acpx 文本渲染契约可精确识别 thinking 边界 | `acpx/dist/output-CRzkZC_7.js#L833-L841`：首行 `[thinking] <first>`，续行固定 11 空格缩进；答案紧随最后一个续行，无空行分隔 |

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 |
|------|------|
| `acpx --help` / `acpx claude --help` | 确认 `--auth-policy`、`--format` 等全局参数 |
| `acpx --format json` 实机往返 | 观察 ACP 事件流：`agent_thought_chunk` 与 `agent_message_chunk` 分离 |
| 手工 export 环境变量后的 `acpx ... claude` 往返 | 证明代理 env 是本机认证缺口 |
| `researchclaw doctor -c <acp 配置> --acp-probe` | 复现 `''` 输出并作为最终验收命令 |
| acpx 安装目录源码 | 确认 `[thinking]` 首行 + 11 空格续行的渲染契约 |

### 2.2 调研范围

- **时间范围**: 2026-12-08（P-323 合并后）
- **领域**: ACP 子进程环境、acpx 文本输出解析、thinking 剥离
- **排除**: 凭据存储、登录流程、Claude 模型选择、B 站部署

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 子进程环境透传 | Python `subprocess` 的 `env=` 参数 | 零 | 标准库 | 直接复用 |
| acpx 认证策略 | `acpx --auth-policy`（P-322 已接入） | 零 | 本地 CLI | 直接复用 |
| thinking/答案分离 | `acpx --format json`（ACP 事件流） | 中 | 输出体积大、需新解析路径 | 不采用，改为文本契约行式剥离 |
| 诊断入口 | 既有 `check_acp_auth` / `doctor --acp-probe` | 零 | 已有 | 直接复用 |
| 配置框架 | 既有 `AcpConfig` / `validate_config` | 零 | 已有 | 直接复用 |

- **自研理由**：仅需在既有 acpx 调用点补齐 `env=`，并按 acpx 已稳定的文本渲染契约修正剥离规则。
- **未采用 JSON 格式的证据**：一次单行答案的 JSON 事件流约 34 KB；按 `agent_message_chunk` 逐 token 输出，长文本响应会产生大量 JSON 包装，收益不足以抵消体积与新增解析面。

## 3. 调研发现

1. 本机认证缺口不是“没有凭据”，而是**用户级 Claude settings 未被 acpx 加载**；把 `ANTHROPIC_BASE_URL`/`ANTHROPIC_AUTH_TOKEN` 注入 acpx 子进程后，往返返回 `ARC_ACP_OK`（exit 0）。
2. ResearchClaw 的 5 个 acpx 子进程站点（sessions ensure、sessions new、warm-up、prompt、close）全部继承父进程环境，没有配置化入口。
3. acpx 文本输出中 thinking 与答案之间**没有空行**；旧正则 `\[thinking\].*?(?=\n\n...)` 会删到下一个空行，导致单行答案被吞。
4. acpx thinking 续行固定使用 11 个空格对齐 `[thinking] `，可据此区分 thinking 与紧随其后的答案。
5. `--auth-policy skip` 只改变认证缺失时的策略，不提供凭据（P-322 结论仍成立）。

## 4. 综合分析

| 方案 | 评价 |
|---|---|
| 只写文档要求用户手工 export | 不可复现，重连/子进程路径仍会丢环境 |
| 自动读取 `~/.claude/settings.json` 注入 | 隐式、平台相关，且会扩大凭据读取面 |
| 新增 `llm.acp.env` 并统一注入（本批） | 显式、可测试、覆盖全部 acpx 调用点 |
| 改用 `--format json` 解析答案 | 事件更精确，但输出体积与解析面显著增大 |
| 修正 `[thinking]` 剥离为行式契约（本批） | 最小改动，直接修复单行答案被吞 |

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| R-1 | 五个问题均有代码/实机锚点 |
| R-2 | §2.5 覆盖 subprocess env、acpx 参数、JSON 事件流与诊断入口 |
| R-3 | 明确不读取/不存储用户凭据，`llm.acp.env` 由运维显式配置 |
| R-4 | 实机 `doctor --acp-probe` 在配置 env 后返回 pass |
