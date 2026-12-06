---
id: arc-stage10-late-write-contract-gate-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-06
depends: [arc-stage10-late-write-contract-gate-IMPLEMENTATION]
upstream: arc-stage10-late-write-contract-gate-IMPLEMENTATION
---

# 检查表：Stage 10 晚写契约门（P-299）

## 1. 功能核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 静态检查命中 | 本地 dataclass 返回 → `_data_entry_return_issues` 报 `data.py` 与 `get_dataset` | ✅ |
| C-2 | dict 返回不误报 | `return {"X": ..., "y_next": ...}` → 0 问题 | ✅ |
| C-3 | 合并拒绝回归 | 修复文件把 dict 改成 dataclass → `_merge_repair_files` 保留旧内容 | ✅ |
| C-4 | 合并接受修复 | dataclass 改成 dict → 正常合并 | ✅ |
| C-5 | 候选门 | `_new_contract_issues` 对新增数据入口问题返回 `[data_entry]` | ✅ |
| C-6 | 回归 | 定向 117 passed（新增 5）；相关 442 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 通过 |
| step-gate | 5/5 |
| verify-anchor | 锚点真实 |
| backflow-audit | 0 |
| step_enforce | digest_bound=1 |
| console_gen | 一致 |
| repo_stats | 一致 |
| pre-commit | 全绿 |
