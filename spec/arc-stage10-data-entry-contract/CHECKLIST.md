---
id: arc-stage10-data-entry-contract-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-01
depends: [arc-stage10-data-entry-contract-IMPLEMENTATION]
upstream: arc-stage10-data-entry-contract-IMPLEMENTATION
---

# 检查表：Stage 10 数据入口契约与 GitHub 检索降噪（P-257）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 缺入口注入 | 蓝图只有 `FinancialRegimeDataset` 类时，`data.py` 获得 `get_dataset` 且 `declared_symbols` 可见 | ✅ |
| C-2 | 已声明不重复 | 蓝图已有 `load_dataset` 时返回 False，函数列表不重复 | ✅ |
| C-3 | purpose 匹配 | 模块名非 data 但 purpose 含 Dataset 时仍注入 | ✅ |
| C-4 | 无 data 模块 | 只有 `methods.py`/`config.py` 时不注入，不污染模型模块 | ✅ |
| C-5 | 幂等 | 连续两次调用只注入一次 | ✅ |
| C-6 | canonical 落盘 | `_phase1_blueprint` 后重新加载蓝图，`data.py` 含 `get_dataset` | ✅ |
| C-7 | 提示词 | 规划提示与单文件提示均含 `get_dataset(config)`；YAML 示例不再是 `get_dataloaders` | ✅ |
| C-8 | 无 token 零 HTTP | `GitHubClient(token="").search_code(...)` 返回 `[]` 且 `_get` 未被调用 | ✅ |
| C-9 | agent 跳过 | 无 token 时 `search_code` 未被调用，整体仍返回 `CodeSearchResult` | ✅ |
| C-10 | 401 提示 | `_get` 对 401 输出含 `GITHUB_TOKEN` 的提示 | ✅ |
| C-11 | 定向测试 | 40 passed | ✅ |
| C-12 | Stage 10 回归 | 184 passed | ✅ |
| C-13 | 契约回归 | 108 passed | ✅ |
| C-14 | executor/config | 247 passed | ✅ |
| C-15 | B 站定向重生成 | 用现有蓝图与本地 qwen 只重生成 `data.py`：`declared` 含 `get_dataset`，probe `data:get_dataset` 与 `dataset_shape` 均 ok，下一失败为 `train` | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5 |
| verify-anchor | 9 锚点全真实（0 硬性 / 0 软性） |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch，digest_bound=1） |
| console_gen | 一致 |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 10 道全绿 |
