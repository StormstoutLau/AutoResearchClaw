---
id: arc-acp-operability-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-acp-operability-IMPLEMENTATION]
upstream: arc-acp-operability-IMPLEMENTATION
---

# 检查表：P-322

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 配置面 | `llm.acp.auth_policy` 解析为 skip/fail；非法值报错 | ✅ |
| C-2 | 会话透传 | sessions ensure/new 与 warm-up 均带 `--auth-policy` | ✅ |
| C-3 | 提示透传 | CLI 与 stdin 两种 prompt 均带 `--auth-policy` | ✅ |
| C-4 | 关闭透传 | close 调用同样带策略 | ✅ |
| C-5 | 默认兼容 | 未配置策略时不追加任何参数 | ✅ |
| C-6 | 探测成功 | `ARC_ACP_OK` 往返 → pass | ✅ |
| C-7 | 认证分类 | `Authentication required` → fail 且给出凭据建议 | ✅ |
| C-8 | doctor 接线 | 默认不探测；`--acp-probe` 才追加 acp_auth | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p322_acp_operability.py` | 9 passed（新增 9） |
| 相关回归（ACP + health + config） | 97 passed |
| 全量 `tests` | 4926 passed / 111 skipped / 6 failed（6 项均为本机环境既有失败：Keras 3 ×4、Windows bash 路径、shell hook；较 P-321 的 4917 恰增 9 条本批测试） |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | ✅ 4 文件 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 11 锚点真实 / 0 硬性 / 0 软性 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ batch P-322，digest_bound=1 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=317） |
| pre-commit | ✅ 10 hooks 全部通过 |
