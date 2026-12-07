---
id: arc-acp-operability-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-acp-operability-DESIGN]
upstream: arc-acp-operability-DESIGN
---

# 实施：P-322 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/config.py` | `AcpConfig.auth_policy`（默认空）；解析去空白转小写；`validate_config` 拒绝非 skip/fail |
| `researchclaw/llm/acp_client.py` | `ACPConfig.auth_policy`；`from_rc_config` 透传；新增 `_acpx_prefix()`；sessions ensure/new、warm-up、CLI/stdin prompt、close 共 6 处统一加 `--auth-policy` |
| `researchclaw/health.py` | 新增 `check_acp_auth`（临时 cwd、一次往返、`ARC_ACP_OK` 校验、认证失败分类）；`run_doctor(..., acp_probe=False)` 接线 |
| `researchclaw/cli.py` | `doctor --acp-probe`，透传 `run_doctor` |
| `tests/test_p322_acp_operability.py`（新增） | 9 例：会话/warm-up 透传、两种 prompt 透传、空策略不传、配置解析、非法值拒绝、探测成功/认证失败/超时、doctor 探测 opt-in |
| `spec/arc-acp-operability/` | 本批四文档 |

无新增依赖：仅用既有 `acpx` 全局参数与客户端。

## 2. 行为变化

1. 运维可在 `llm.acp.auth_policy` 选择 `skip`/`fail`，所有 acpx 调用行为一致（含重连与关闭）。
2. `researchclaw doctor --acp-probe` 能区分“二进制存在”与“认证可用”，认证缺失时给出凭据修复建议。
3. 默认 doctor 行为不变，不多消耗模型调用。
4. 非法 `auth_policy` 在配置校验阶段即报错。

## 3. 本地探测现状（如实）

- 本机仍未配置 ACP 凭据；`doctor --acp-probe` 预期返回 fail（`ACP authentication required`）并给出凭据建议。
- 本批不伪造通过；凭据就绪后同一命令可直接复验。

## 4. 验证

- 定向 `tests/test_p322_acp_operability.py`：9 passed。
- 相关回归（ACP、health、config）：97 passed。
- `researchclaw doctor --help` 已显示 `--acp-probe`。
- 全量 `pytest tests -q`：见 CHECKLIST。
- 门禁：见 CHECKLIST。

## 5. 边界

- 不实现登录/凭据存储。
- `skip` 不等于“有凭据”；仅在认证缺失时决定跳过或失败。
- 不改变 Stage 10 与 ACP 会话内容逻辑。
