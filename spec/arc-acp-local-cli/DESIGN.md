---
id: arc-acp-local-cli-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-acp-local-cli-RESEARCH]
upstream: arc-acp-local-cli-RESEARCH
---

# 设计：ACP 本机 CLI 环境与答案保留（P-324）

## 1. 配置面（B-1）

| ID | 规则 |
|---|---|
| B-1-1 | `llm.acp.env` 为字符串映射，键值均转字符串；空键/空值跳过 |
| B-1-2 | `AcpConfig.env` 用排序后的 `tuple[tuple[str, str], ...]` 保存，保持 frozen dataclass 可哈希 |
| B-1-3 | `validate_config` 拒绝非映射（含非二元组序列）的 `llm.acp.env` |
| B-1-4 | `to_dict()`/`asdict` 产生的二元组序列可再次解析，保证配置往返 |

## 2. 环境注入（B-2）

| ID | 规则 |
|---|---|
| B-2-1 | `ACPConfig.env: dict[str, str]`；`from_rc_config` 从 `AcpConfig.env` 转换 |
| B-2-2 | `_subprocess_env()` 返回 `{**os.environ, **env}`；未配置时返回 `None`（纯继承） |
| B-2-3 | 覆盖 5 个代码站点的全部 6 条调用路径：sessions ensure/new、warm-up、CLI prompt、stdin prompt、close |
| B-2-4 | 同一环境同时用于 `subprocess.run` 与 `Popen`，重连路径行为一致 |
| B-2-5 | 不在日志或错误文本中输出 env 值 |

## 3. doctor 接线（B-3）

| ID | 规则 |
|---|---|
| B-3-1 | `check_acp_auth(..., env=None)` 把 env 传入探测客户端 |
| B-3-2 | `run_doctor` 从配置读取 `llm.acp.env` 并透传；探测仍为 opt-in |
| B-3-3 | 认证失败的修复建议补充 `llm.acp.env`（例如 `ANTHROPIC_BASE_URL` / `ANTHROPIC_AUTH_TOKEN`） |

## 4. thinking 剥离（B-4）

| ID | 规则 |
|---|---|
| B-4-1 | 按 acpx 渲染契约逐行处理：删除 `[thinking]` marker 行 |
| B-4-2 | 仅删除紧邻 marker/续行且以 11 个空格开头的续行；遇到其他行立即结束 thinking 状态 |
| B-4-3 | 答案行原样保留；thinking 之外的 11 空格缩进文本不受影响 |
| B-4-4 | 其余阶段（`<think>`、insight、`[plan]`、acpx 元数据行、空行收敛）保持 P-319 行为 |

## 5. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-324-1 | 用配置项而非自动读取用户 settings | 显式、可测试，不扩大凭据读取面 |
| D-324-2 | 不采用 `--format json` 传输 | 输出体积大、解析面广；文本契约已足够确定 |
| D-324-3 | 续行只认 11 空格，不认任意缩进 | 避免误删正文中的缩进代码/列表 |
| D-324-4 | 空 env 不传 `env=` | 保持既有继承语义与 P-319 行为 |

## 6. 边界

- 不实现登录流程、不存储 token、不修改 `~/.claude/settings.json`。
- 不改变其他 provider 的 thinking 处理语义；仅 `[thinking]` 阶段由块正则改为行式。
- 不改变 ACP 会话隔离、用量记录、输出约束与 Stage 10 逻辑。
- 本批为本地 ACP 可用性修复，不要求 B 站部署。

## 7. 验收

见 [CHECKLIST](./CHECKLIST.md)。
