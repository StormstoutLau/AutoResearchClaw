---
id: arc-stage10-repair-recovery-paths-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-repair-recovery-paths-DESIGN]
upstream: arc-stage10-repair-recovery-paths-DESIGN
---

# 实施：P-307 改动清单

## 1. 代码

| 文件 | 改动 |
|---|---|
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 新增 `_entrypoint_recovery_candidates`；入口候选被拒后按 patched → synthesized 恢复并复检契约 |
| 同上 | 新增 `_symbol_names`、`_symbol_slice_repair`；`_repair_large_file_for_symbols` 在块编辑失败后按符号切片重试 |

## 2. 测试

`tests/test_p307_recovery_paths.py`（5 例）：

- 旧入口补守卫后通过 `entrypoint_issues`；
- 无可调用入口时合成驱动并通过契约；
- `missing symbol` 行归一化为标识符；
- 切片定义被正确追加且可编译；
- 定义错名字时返回 None。

## 3. 验证

- 定向 5 passed；相关回归 249 passed。
- 门禁：dc / step-gate / verify-anchor / backflow / step_enforce / console / repo_stats / pre-commit。

## 4. 边界

- 恢复候选数量有限（最多 2 个），不引入循环重试。
- 不修改探针修复与 Review 合并路径。
