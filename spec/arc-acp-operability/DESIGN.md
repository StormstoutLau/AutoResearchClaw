---
id: arc-acp-operability-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-acp-operability-RESEARCH]
upstream: arc-acp-operability-RESEARCH
---

# 设计：ACP 认证策略与诊断（P-322）

## 1. 配置面（A-1）

| ID | 规则 |
|---|---|
| A-1-1 | `llm.acp.auth_policy` 取值 `skip` / `fail`；空 = 不传，保持 acpx 默认 |
| A-1-2 | 解析时去空白并转小写 |
| A-1-3 | `validate_config` 对其他取值报配置错误 |
| A-1-4 | `AcpConfig` 与 `ACPConfig` 均带该字段，`from_rc_config` 透传 |

## 2. 参数透传（A-2）

| ID | 规则 |
|---|---|
| A-2-1 | 统一由 `_acpx_prefix()` 生成 `[acpx, --auth-policy, <policy>]`（policy 非空时） |
| A-2-2 | 覆盖 6 处调用：sessions ensure/new、warm-up、CLI prompt、stdin prompt、close |
| A-2-3 | 参数位于 agent 子命令之前，符合 acpx 全局参数语义 |

## 3. 认证探测（A-3）

| ID | 规则 |
|---|---|
| A-3-1 | `check_acp_auth` 以临时 cwd、`researchclaw-probe-<pid>` 会话发一次提示，要求返回 `ARC_ACP_OK` |
| A-3-2 | 返回包含 `ARC_ACP_OK` → pass；输出异常 → warn |
| A-3-3 | 异常文本含 `auth` → fail，修复建议指向凭据（`ANTHROPIC_API_KEY`/`CLAUDE_CODE_OAUTH_TOKEN`/完成登录） |
| A-3-4 | 其他异常（含超时）→ warn，指向安装与 `llm.acp` 配置 |
| A-3-5 | 探测结束 best-effort 关闭会话；doctor 不因探测异常抛出 |

## 4. doctor 接线（A-4）

| ID | 规则 |
|---|---|
| A-4-1 | `run_doctor(config_path, *, acp_probe=False)`；默认不探测 |
| A-4-2 | `researchclaw doctor --acp-probe` 显式开启；仅 provider=acp 时生效 |
| A-4-3 | 探测使用配置中的 `agent` / `acpx_command` / `auth_policy` |

## 5. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-322-1 | auth_policy 默认空，不改变既有行为 | 兼容未配置用户；skip/fail 由运维显式选择 |
| D-322-2 | 探测默认关闭，只做显式 `--acp-probe` | 一次真实往返约 24s，常规体检不应付出该成本 |
| D-322-3 | 认证失败归类为 fail 且给出凭据修复建议 | “二进制存在”不等于“可用”，doctor 应暴露真实可用性 |
| D-322-4 | 不在仓内保存或读取凭据 | 凭据由部署环境提供，缩小安全面 |

## 6. 边界

- 不实现登录流程、不存储 token。
- `--auth-policy skip` 只改变 acpx 策略，**不提供凭据**。
- 不改变 P-319 的会话隔离、用量记录与输出约束。

## 7. 验收

见 [CHECKLIST](./CHECKLIST.md)。
