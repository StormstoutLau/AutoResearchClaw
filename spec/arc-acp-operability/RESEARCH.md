---
id: arc-acp-operability-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: []
upstream: null
---

# 调研：ACP 可运维性（P-322）

## 1. 问题（P-319 冒烟遗留）

| ID | 问题 | 证据 |
|---|---|---|
| Q-1 | 端到端冒烟因 ACP 认证阻塞 | [P-319 IMPLEMENTATION](../arc-acp-mode-hardening-impl/IMPLEMENTATION.md#L36-L48)：`RUNTIME: Authentication required`，`--auth-policy skip` 同样失败，环境无 `ANTHROPIC_API_KEY` / `CLAUDE_CODE_OAUTH_TOKEN` |
| Q-2 | acpx 提供 `--auth-policy skip\|fail`，但本仓配置与客户端从未透传 | 当前 `AcpConfig` / `ACPConfig` 才新增 `auth_policy`（[config.py](../../researchclaw/config.py#L269)、[acp_client.py](../../researchclaw/llm/acp_client.py#L48)）；此前 acpx 调用列表无该参数 |
| Q-3 | doctor 只查 agent 二进制存在，无法区分认证失败 | [health.py](../../researchclaw/health.py#L665-L682) 仅 `shutil.which` |
| Q-4 | 没有可复现的 ACP 往返检查；每次冒烟靠临时脚本 | P-319 冒烟脚本位于本机 Temp，未入库；doctor 无 ACP 探测入口 |

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 |
|------|------|
| `acpx --help` | 确认 `--auth-policy` 为全局参数，取值 skip/fail |
| 本机 P-319 冒烟记录 | 确认失败形态与凭据缺口 |
| 本仓 `ACPClient` / `run_doctor` | 定位可透传点与健康检查入口 |

### 2.2 调研范围

- **时间范围**: 2026-12-07（P-319 冒烟之后）
- **领域**: ACP 配置面、acpx 参数透传、doctor 诊断
- **排除**: 凭据存储、代理/网关、模型选择

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 认证策略参数 | `acpx --auth-policy`（已有全局参数） | 零 | 本地 CLI | 直接复用 |
| 认证状态探测 | `ACPClient.chat` 真实往返 | 低 | 消耗一次 agent turn，需 opt-in | 复用客户端 |
| 健康检查框架 | `CheckResult` / `run_doctor` / `doctor --flag` | 零 | 已有 | 直接复用 |
| 凭据管理 | 环境变量（`ANTHROPIC_API_KEY` 等） | 零 | 由部署环境提供 | 不新增存储 |

- **自研理由**：只有“真实往返 + 错误分类”能区分二进制存在与认证缺失；本仓已有客户端与 doctor 框架，组合即可。
- **未采用工具的证据**：`shutil.which` 无法发现 `RUNTIME: Authentication required`；静态配置检查无法验证凭据有效性。

## 3. 调研发现

1. `--auth-policy` 是 acpx 全局参数，必须位于 agent 子命令之前；skip/fail 只决定“认证缺失时如何处理”，并不提供凭据。
2. 认证失败只在真实提示调用时出现，`sessions ensure/new` 可以通过。
3. doctor 若默认执行真实往返，会让常规体检多花一次模型调用；应做成显式 `--acp-probe`。
4. 认证失败信息可以稳定分类：`Authentication required` → 凭据缺失/未完成登录；超时 → 连通性问题。
5. 透传点共有 6 处：sessions ensure、sessions new、warm-up、CLI prompt、stdin prompt、close；必须统一，否则重连路径行为不一致。

## 4. 综合分析

| 方案 | 评价 |
|---|---|
| 只写文档说明手工配置 | 无法防止参数遗漏，重连路径仍不一致 |
| 默认在 doctor 里跑真实提示 | 常规体检变慢且无谓消耗模型调用 |
| 配置项 + 全局前缀统一透传 + opt-in 探测（本批） | 覆盖 Q-2..Q-4，且不伪造凭据 |
| 内置凭据管理/登录流程 | 超出调用层职责，安全面大 |

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| R-1 | 四个问题均有代码或文档锚点 |
| R-2 | §2.5 覆盖 acpx 参数、客户端往返、doctor 框架与凭据边界 |
| R-3 | 明确 auth_policy 不提供凭据 |
| R-4 | 探测默认关闭，显式开启才消耗一次调用 |
