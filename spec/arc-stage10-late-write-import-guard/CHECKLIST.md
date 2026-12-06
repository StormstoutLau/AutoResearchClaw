---
id: arc-stage10-late-write-import-guard-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-06
depends: [arc-stage10-late-write-import-guard-IMPLEMENTATION]
upstream: arc-stage10-late-write-import-guard-IMPLEMENTATION
---

# 检查表：Stage 10 晚写路径导入守卫（P-297）

## 1. 功能核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 声明文件不改名 | `check_filename_collisions({"config.py"}, declared_files={"config.py"})` 为 0；`deep_validate_files` 无 shadow 告警 | ✅ |
| C-2 | 未声明文件仍可告警 | 不传 `declared_files` 时既有 `config.py`/`json.py` 用例仍告警 | ✅ |
| C-3 | 合并拒绝坏导入 | 修复文件引入 `experiment_config` → `_merge_repair_files` 保留旧内容 | ✅ |
| C-4 | 合并接受修复 | 把坏导入改成 `from config import Config` → 正常合并 | ✅ |
| C-5 | 候选回归拒绝 | `_new_contract_issues` 对新增导入问题返回 `[imports]` | ✅ |
| C-6 | 探针修复指令 | `dataset_shape` + `must be a mapping` 文本含 `plain dict`、`y_next`、`return {"X": ds.X` | ✅ |
| C-7 | 其它 shape 错误不误伤 | `X must be 2-D` 不附 mapping 指令 | ✅ |
| C-8 | 回归 | 定向 154 passed（新增 7）；相关 408 passed | ✅ |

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
