---
id: arc-acp-local-cli-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-08
depends: [arc-acp-local-cli-IMPLEMENTATION]
upstream: arc-acp-local-cli-IMPLEMENTATION
---

# 检查表：P-324

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 配置解析 | `llm.acp.env` 映射解析为排序二元组；值转字符串 | ✅ |
| C-2 | 配置校验 | 非映射 `llm.acp.env` 在 `validate_config` 报错 | ✅ |
| C-3 | 配置往返 | `to_dict()`/`asdict` 的二元组序列可再次解析 | ✅ |
| C-4 | 会话透传 | sessions ensure/new 与 warm-up 收到合并 env | ✅ |
| C-5 | 提示透传 | `Popen`（CLI/stdin）收到合并 env | ✅ |
| C-6 | 关闭透传 | close 调用收到合并 env | ✅ |
| C-7 | 默认兼容 | 未配置 env 时 `env=None`，纯继承 | ✅ |
| C-8 | doctor 接线 | `check_acp_auth` 与 `run_doctor` 透传配置 env | ✅ |
| C-9 | thinking 剥离 | `[thinking]` 后单行答案保留；11 空格续行移除 | ✅ |
| C-10 | 实机可用 | `doctor --acp-probe` 返回 `acp_auth: ACP round-trip ok` / PASS | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p324_acp_local_cli.py` | 12 passed（新增 12） |
| `tests/test_p322_acp_operability.py` + 新增 | 21 passed |
| thinking 回归 | 9 passed |
| 相关回归（ACP/config/health/boundary/ssh） | 207 passed |
| 全量 `tests` | 4942 passed / 111 skipped / 6 failed（6 项均为本机环境既有失败：Keras 3 ×4、Windows bash 路径、shell hook；较 P-323 的 4930 恰增 12 条本批测试） |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | ✅ 4 文件 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 11 锚点真实 / 0 硬性 / 0 软性 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ batch P-324，digest_bound=1 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=319） |
| pre-commit | ✅ 10 hooks 全部通过 |
