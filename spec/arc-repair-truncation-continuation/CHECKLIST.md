---
id: arc-repair-truncation-continuation-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-08
depends: [arc-repair-truncation-continuation-IMPLEMENTATION]
upstream: arc-repair-truncation-continuation-IMPLEMENTATION
---

# 检查表：P-325

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 请求预算 | per-file 修复显式传 `_FILE_REPAIR_MAX_TOKENS=16384` | ✅ |
| C-2 | 调用点接线 | 静态修复循环调用 `_request_file_repair` | ✅ |
| C-3 | 截断续写 | 首轮 truncated → 续写 32768，合并后内容完整 | ✅ |
| C-4 | 续写失败 | 续写仍 truncated → 保持 `truncated=True` 并被拒绝 | ✅ |
| C-5 | 既有路径 | 主循环/符号修复/regen/ablation 未改动 | ✅ |
| C-6 | 记录语义 | trace 仍记录最终 truncated；abort 阈值不变 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p325_repair_truncation.py` | 4 passed（新增 4） |
| 定向（+ `test_codegen_truncation` / `test_p308`） | 39 passed |
| Stage 10 相关回归 | 108 passed |
| 全量 `tests` | 4946 passed / 111 skipped / 6 failed（6 项均为本机环境既有失败：Keras 3 ×4、Windows bash 路径、shell hook；较 P-324 的 4942 恰增 4 条本批测试） |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | ✅ 4 文件 0 违规 |
| step-gate | ✅ 5/5 步一致 |
| verify-anchor | ✅ 10 锚点真实 / 0 硬性 / 0 软性 |
| backflow-audit | ✅ 0 待回写 |
| step_enforce | ✅ batch P-325，digest_bound=1 |
| console_gen | ✅ 已刷新 |
| repo_stats | ✅ 一致（P 批次=320） |
| pre-commit | ✅ 10 hooks 全部通过 |
