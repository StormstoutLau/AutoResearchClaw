---
id: arc-acp-mode-hardening-impl-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-acp-mode-hardening-impl-DESIGN]
upstream: arc-acp-mode-hardening-impl-DESIGN
---

# 实施：P-319 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/llm/acp_client.py` | `from_rc_config` 增加 `run_id`/`cwd`；新增 `_session_name`（sha1 前 8 位）；`chat()` 追加输出约束、计时并回填字符/耗时；新增 `_constraint_block`；`_resolve_acpx` 经 PATH 解析裸名；`sessions`/warm-up 超时改为 120s/180s |
| `researchclaw/llm/client.py` | `LLMResponse` 新增 `prompt_chars`、`response_chars`、`elapsed_sec`（默认 0） |
| `researchclaw/evidence/llm_trace.py` | trace 行非零写入字符/耗时字段 |
| `researchclaw/llm/__init__.py` | `create_llm_client(config, *, run_id="", cwd=None)`；ACP 分支透传 |
| `researchclaw/pipeline/executor.py` | ACP 客户端创建传 `run_id` 与 `cwd=str(run_dir)` |
| `researchclaw/health.py` | `check_acp_agent` 成功详情标注 `independent_reviewer=false` |
| `tests/test_p319_acp_hardening.py`（新增） | 10 例：run 级会话名、空 run_id、cwd 覆盖、PATH 解析、字符/耗时、trace 字段、JSON/长度约束、默认禁工具、健康检查标注、factory 透传 |
| `spec/arc-acp-mode-hardening-impl/` | 本批四文档 |

无新增依赖：仅用标准库 `hashlib`/`shutil`/`time`。

## 2. 行为变化

1. 同一机器上不同 `run_id` 使用不同 ACP 会话，互不污染；不传 `run_id` 时行为与旧版一致。
2. 每次 ACP 调用的提示词与响应字符数、耗时进入 `llm_calls.jsonl`，可审计。
3. 所有 ACP 提示词显式禁止工具调用；`json_mode` 与 `max_tokens` 以文本约束表达。
4. ACP agent 默认工作目录为 run 目录；Windows 下裸名 `acpx` 可解析到 `acpx.cmd`。
5. 健康检查明确提示评审非独立。

## 3. 本地冒烟记录（如实）

| 步骤 | 命令 | 结果 |
|---|---|---|
| CLI 可用性 | `claude -p "Reply with exactly: ARC_CLI_OK"` | ✅ 约 23.7s 返回 `ARC_CLI_OK` |
| acpx 版本 | `acpx --version` | ✅ 0.23.0 |
| 会话创建 | `acpx --ttl 0 --cwd <tmp> claude sessions new --name arc-p319-manual` | ✅ 创建成功 |
| 提示调用 | 经 acpx 发送普通提示 | ❌ `[error] RUNTIME: Authentication required`（exit 1） |
| 认证策略 | 追加 `--auth-policy skip` | ❌ 同样失败 |
| 环境检查 | `ANTHROPIC_API_KEY` / `CLAUDE_CODE_OAUTH_TOKEN` / `ANTHROPIC_AUTH_TOKEN` | 均未设置 |

**结论**：acpx 的 ACP 认证独立于 `claude` CLI 登录态；本机未配置 ACP 认证，端到端冒烟 **BLOCKED**。单元测试使用 fake transport 覆盖逻辑，不把未验证的端到端写成功。认证就绪后可直接用同一客户端复验。

## 4. 验证

- 定向 `tests/test_p319_acp_hardening.py`：10 passed。
- 全量 `pytest tests -q`：见 CHECKLIST。
- 门禁：见 CHECKLIST。

## 5. 边界

- 未做 token 计量与成本核算。
- 未改 `review_service.py`：ACP 路径的 `independent` 已恒为 False（无独立 reviewer、`ACPConfig` 无 `primary_model`）。
- 未把 ACP 切换为 B 站主链路默认 provider。
