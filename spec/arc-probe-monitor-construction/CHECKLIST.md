---
id: arc-probe-monitor-construction-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-08
depends: [arc-probe-monitor-construction-IMPLEMENTATION]
upstream: arc-probe-monitor-construction-IMPLEMENTATION
---

# 检查表：P-323

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 调参型构造 | `(window, w, tau, ...)` 用无参构造，默认值生效 | ✅ |
| C-2 | 名称映射 | `(model, config)` 仍按参数名接收 model/config | ✅ |
| C-3 | 配置构造 | `(config)` 仍接收配置对象 | ✅ |
| C-4 | 运行期 TypeError | 签名可绑定但内部失败时继续候选，最终报告构造不匹配 | ✅ |
| C-5 | 错误可行动 | 消息含“or no arguments”、签名与最后一次 TypeError | ✅ |
| C-6 | 语义不变 | 不改 score/threshold 契约与修复轮数 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p323_probe_monitor_construction.py` | 4 passed（新增 4；经 `PROBE_SCRIPT` 命名空间执行） |
| 相关回归（探针 6 文件 + 本批） | 88 passed |
| 全量 `tests` | 4930 passed / 111 skipped / 6 failed（6 项均为本机环境既有失败：Keras 3 ×4、Windows bash 路径、shell hook；较 P-322 的 4926 恰增 4 条本批测试） |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | ✅ 4 文件 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 10 锚点真实 / 0 硬性 / 0 软性 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ batch P-323，digest_bound=1 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=318） |
| pre-commit | ✅ 10 hooks 全部通过 |
