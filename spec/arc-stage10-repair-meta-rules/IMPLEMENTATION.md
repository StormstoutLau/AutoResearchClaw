---
id: arc-stage10-repair-meta-rules-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-repair-meta-rules-DESIGN]
upstream: arc-stage10-repair-meta-rules-DESIGN
---

# 实施：P-308 改动清单

## 1. 代码

`researchclaw/pipeline/stage_impls/_code_generation.py`：

- 新增 `_no_new_diagnosis`、`_repair_regressed`、`_is_small_file`；
- 逐文件修复循环记录 `_last_issue_digest`，诊断相同即 `repair_stalled` 并 `break`；
- 接受修复前用 `validate_code` 比较 error 数，增加则 `repair_rolled_back` 并保留原文件；
- `_repair_one_file_for_symbols` 的协议切换分支增加小文件保护（≤120 行不切换）。

## 2. 测试

`tests/test_p308_repair_meta_rules.py`（3 例）：

- 空 previous 不触发停滞；
- error 数比较（增/等/减）；
- 小文件阈值 120/121 行与空串。

## 3. 验证

- 定向 3 passed；相关回归 369 passed。
- 门禁：dc / step-gate / verify-anchor / backflow / step_enforce / console / repo_stats / pre-commit。

## 4. 边界

- 不改 `select_repair_protocol` 本身的判定，只限制其在入口处的作用范围。
- 不改探针修复预算与块编辑协议实现。
