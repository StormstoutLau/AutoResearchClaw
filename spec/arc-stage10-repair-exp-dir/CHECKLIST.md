---
id: arc-stage10-repair-exp-dir-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-08
depends: [arc-stage10-repair-exp-dir-IMPLEMENTATION]
upstream: arc-stage10-repair-exp-dir-IMPLEMENTATION
---

# 检查表：P-338

## 1. 验收

| ID | 判据 | 证据 |
|---|---|---|
| A-1 | `exp_dir` 赋值先于 per-file 预检使用 | `test_exp_dir_is_bound_before_per_file_preflight` |
| A-2 | B 站原路径不再 `UnboundLocalError` | ✅ `g7-baseline-p338`：models.py / methods.py `repair_accepted`，per-file 事务预检正常执行；Stage 10 因 data.py 语法问题进入重试（模型输出，非本缺陷） |
| A-3 | 相关回归全绿；全量无新增失败 | 55 passed；全量 5021 passed / 111 skipped / 6 既有环境失败 |

## 2. 文档一致性

| 检查项 | 结果 |
|---|---|
| RESEARCH 现场与 DESIGN 决策一致 | ✅ |
| DESIGN 决策与 IMPLEMENTATION 文件清单一致 | ✅ |
| CHECKLIST A-1..A-3 可回指 | ✅ |

## 3. 门禁

| 项 | 结果 |
|---|---|
| 定向相关 | ✅ 55 passed |
| 全量 | ✅ 5021 passed / 111 skipped / 6 既有环境失败 |
| dc / step-gate / verify-anchor / backflow / step_enforce | ✅ dc 4/0、step-gate 5/5、verify-anchor 11、backflow 0、step_enforce digest_bound=1 |
| console / repo_stats / pre-commit | ✅ console 已刷新；repo_stats P=333 一致；pre-commit 10/10 |
