---
id: arc-import-check-annotated-exports-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-import-check-annotated-exports-IMPLEMENTATION]
upstream: arc-import-check-annotated-exports-IMPLEMENTATION
---

# 检查表：P-320

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 注解赋值导出 | `X: T = v` 被导入不再误报 | ✅ |
| C-2 | 普通赋值导出 | `X = v` 行为不变 | ✅ |
| C-3 | 异步函数导出 | `async def` 被导入不再误报 | ✅ |
| C-4 | 无值注解 | `X: T` 仍不算导出 | ✅ |
| C-5 | 真实缺失名 | 继续报 `not defined ... will crash` | ✅ |
| C-6 | 修复语义 | 修复提示词与目标文件选择未改动 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p320_import_annotated_exports.py` | 5 passed（修复前 2 failed / 3 passed） |
| 相关回归 | 53 passed |
| 全量 `tests` | 4894 passed / 111 skipped / 7 failed（6 项为本机环境既有失败；第 7 项 `test_ssh_and_colab_sandbox::test_submit_and_collect` 为偶发，单独复跑 1 passed） |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | ✅ 4 文件 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 10 锚点真实 / 0 硬性 / 0 软性 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ batch P-320，digest_bound=1 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=314） |
| pre-commit | ✅ 10 hooks 全部通过 |
