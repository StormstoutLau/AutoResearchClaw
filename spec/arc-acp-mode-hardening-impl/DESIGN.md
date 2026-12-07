---
id: arc-acp-mode-hardening-impl-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-acp-mode-hardening-impl-RESEARCH]
upstream: arc-acp-mode-hardening-impl-RESEARCH
---

# 设计：ACP 模式加固实施（P-319）

## 1. 会话隔离（S-1）

| ID | 规则 |
|---|---|
| S-1-1 | 会话名 = `<llm.acp.session_name 前缀>-<sha1(run_id)[:8]>` |
| S-1-2 | `run_id` 为空时保留原前缀，兼容显式复用会话的用法 |
| S-1-3 | `create_llm_client(config, run_id=..., cwd=...)` 由 executor 注入；HTTP provider 忽略这两个参数 |

## 2. 用量可观测（S-2）

| ID | 规则 |
|---|---|
| S-2-1 | `LLMResponse` 新增 `prompt_chars`、`response_chars`、`elapsed_sec`，默认 0 |
| S-2-2 | `ACPClient.chat` 记录实际发送提示词长度、剥离 thinking 后的响应长度与墙钟耗时（6 位小数） |
| S-2-3 | `TracingLLM` 仅在字段非零时写入 `llm_calls.jsonl`，旧行保持可解析 |
| S-2-4 | 不伪造 token；`total_tokens` 保持 0 |

## 3. 输出约束（S-3）

| ID | 规则 |
|---|---|
| S-3-1 | 每次提示词末尾追加固定约束：仅文本输出，禁止工具/读写文件/终端命令 |
| S-3-2 | `json_mode=True` 追加“只返回一个 JSON 对象，不要散文与代码围栏” |
| S-3-3 | `max_tokens` 追加字符上限提示（`max_tokens × 4`） |
| S-3-4 | 后置容错解析保持不变；约束失败不抛出 |

## 4. 工具与 cwd 控制（S-4）

| ID | 规则 |
|---|---|
| S-4-1 | executor 创建 ACP 客户端时传 `cwd=<run_dir>`，agent 工作目录默认落在 run 目录 |
| S-4-2 | 配置 `llm.acp.cwd` 保留为兜底（默认 `.`），仅当调用方未注入时生效 |
| S-4-3 | 工具禁用采用提示词级 fail-closed；不使用会话级 `--allowed-tools`，避免破坏跨阶段上下文 |
| S-4-4 | `sessions ensure/new` 超时 30s → 120s，warm-up 60s → 180s（Claude CLI 冷启动约 24s） |
| S-4-5 | `acpx_command` 支持裸名，经 PATH 解析（Windows `acpx.cmd`） |

## 5. 独立性语义（S-5）

| ID | 规则 |
|---|---|
| S-5-1 | ACP 下 `build_reviewer_llm` 返回 None，评审复用生成会话 |
| S-5-2 | `health.check_acp_agent` 成功详情标注 `independent_reviewer=false: reviews reuse the generator session` |
| S-5-3 | `ReviewResult.independent` 继续按现有机械规则计算；`ACPConfig` 无 `primary_model` 且无独立 reviewer，结果恒为 False，无需改动 `review_service.py` |

## 6. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-319-1 | 会话名用 run_id 的 sha1 前 8 位，不用完整 run_id | 满足 acpx 命名长度约束，可复现且不泄露路径 |
| D-319-2 | 字符/耗时由客户端采集并写入既有 trace，不新增文件 | 零迁移成本，审计入口不变 |
| D-319-3 | 输出约束写入提示词而非依赖 `json_mode` | acpx 不转发该参数；提示词约束对任意 agent 生效 |
| D-319-4 | cwd 由 executor 注入 run_dir，配置默认值保持 `.` | 单测与显式复用场景不受影响 |
| D-319-5 | 独立性只做诚实标注，不伪造独立 reviewer | 同一会话自评不构成独立证据 |

## 7. 边界

- 不改变 ACP 协议、acpx 版本与工具链。
- 不改变 Stage 10 生成/探针逻辑。
- 不承诺 token 级成本核算；仅字符与耗时。
- ACP 认证未配置时端到端不可用，属部署前置条件，不在本批代码范围。

## 8. 验收

见 [CHECKLIST](./CHECKLIST.md)。
