---
id: arc-acp-local-cli-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-acp-local-cli-DESIGN]
upstream: arc-acp-local-cli-DESIGN
---

# 实施：P-324 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/config.py` | `AcpConfig.env`（排序二元组）；`_acp_env_pairs` 解析映射与 `asdict` 序列；`_is_acp_env_mapping` + `validate_config` 拒绝非法形状 |
| `researchclaw/llm/acp_client.py` | `ACPConfig.env`；`from_rc_config` 透传（兼容 duck-typed 配置对象）；新增 `_subprocess_env()`；close、sessions ensure/new、warm-up、`Popen` 共 5 个站点统一传 `env=` |
| `researchclaw/health.py` | `check_acp_auth(..., env=None)`；`run_doctor` 读取并透传 `llm.acp.env`；认证失败建议补充 `llm.acp.env` |
| `researchclaw/utils/thinking_tags.py` | `[thinking]` 块正则改为行式剥离：marker 行 + 11 空格续行；答案行保留 |
| `tests/test_p324_acp_local_cli.py`（新增） | 12 例：配置解析/校验/往返、5 站点 env、Popen env、doctor 透传、探测透传、单行答案保留、11 空格续行、thinking 外缩进不误删、`chat()` 实机输出形态 |
| `tests/test_rc_llm.py` | thinking 测试夹具改为 acpx 真实渲染（11 空格续行），并断言续行不泄漏 |
| `tests/boundary_registry.yaml` | acp_client 5 个边界登记更新为 `sourced:_subprocess_env` |
| `spec/arc-acp-local-cli/` | 本批四文档 |

无新增依赖：仅标准库 `subprocess` 与既有 acpx。

## 2. 行为变化

1. 运维可在 `llm.acp.env` 配置代理/凭据环境，所有 acpx 子进程（含重连与关闭）一致继承。
2. 本机 Claude Code（`settingSources=["project","local"]`）可通过 `llm.acp.env` 获得与 CLI 相同的 `ANTHROPIC_BASE_URL`/`ANTHROPIC_AUTH_TOKEN`。
3. `strip_thinking_tags` 不再删除 thinking 后紧跟的单行答案；11 空格续行仍被移除。
4. 未配置 `llm.acp.env` 时 `env=None`，行为与 P-319/P-322 完全一致。
5. 非映射的 `llm.acp.env` 在配置校验阶段报错。

## 3. 实机验证（主控站）

- 临时配置 `%TEMP%\acp-live.yaml`：`provider: acp`、`agent: claude`、`auth_policy: skip`、`env` 含本地代理两项。
- 命令：`python -m researchclaw doctor -c %TEMP%\acp-live.yaml --acp-probe`
- 结果：

```text
✅ acp_auth: ACP round-trip ok (claude, auth_policy=skip)
Result: PASS
```

- 前置对照：手工 export 同两项 env 后 `acpx --auth-policy skip ... claude` 返回 `ARC_ACP_OK`（exit 0）；修复前 doctor 因 thinking 剥离吞答案返回 `unexpected output: ''`。

## 4. 验证

- 定向 `tests/test_p324_acp_local_cli.py` + `tests/test_p322_acp_operability.py`：21 passed。
- thinking 回归（`TestThinkingLeakIssue312` + `TestStripThinkingIsLosslessOnCleanText`）：9 passed。
- 相关回归（ACP、config、health、boundary、ssh）：207 passed。
- 全量与门禁：见 [CHECKLIST](./CHECKLIST.md)。

## 5. 边界

- 不实现登录/凭据存储，不读取 `~/.claude/settings.json`。
- 不采用 `--format json` 传输，不改变 ACP 事件解析路径。
- 不改变 B 站运行链路；B 站 ACP 凭据不在本批范围。
