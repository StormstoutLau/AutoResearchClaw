---
id: arc-stage10-probe-target-scalar-broadcast-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-05
depends: [arc-stage10-probe-target-scalar-broadcast-IMPLEMENTATION]
upstream: arc-stage10-probe-target-scalar-broadcast-IMPLEMENTATION
---

# 检查表：探针修复目标与标量广播（P-291）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | D-291-1 修复目标 | 入口在 `training.py`、异常在 `models.py` 时 `files[0]=="models.py"` | ✅ |
| C-2 | D-291-1 目标来源 | 同时保留 `training.py` 作为候选 | ✅ |
| C-3 | D-291-1 排除项 | 探针脚本路径与 `main.py` 不作为目标 | ✅（代码分支） |
| C-4 | D-291-1 无 traceback 步骤 | `data_entry`/缺入口/超时行为不变 | ✅（既有测试） |
| C-5 | D-291-2 标量广播提示 | `repair_issues` 输出 `Scalar broadcast error` 与 `np.full` | ✅ |
| C-6 | D-291-2 提示措辞 | 明确禁止对标量 `.reshape(dim)` | ✅ |
| C-7 | 定向测试 | probe / layers / diagnostics 合计 54 passed | ✅ |
| C-8 | 真实产物取证 | B 站重放 traceback 内层帧为 `experiment/models.py:146`，旧 `files` 只有 `training.py`；新逻辑会把 `models.py` 前置 | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5（research design implement verify finalize） |
| verify-anchor | 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（digest_bound=1） |
| console_gen | 一致 |
| repo_stats | 一致 |
| pre-commit | 全绿 |
