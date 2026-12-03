---
id: arc-stage10-prior-artifact-stage-filter-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-03
depends: [arc-stage10-prior-artifact-stage-filter-IMPLEMENTATION]
upstream: arc-stage10-prior-artifact-stage-filter-IMPLEMENTATION
---

# 检查表：Stage 12 读取归档实验目录（P-269）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 归档排除 | `stage-10` 与 `stage-10.bak-*` / `stage-10.p242-*` 并存时选 `stage-10` | ✅ |
| C-2 | 目录读取 | `_read_prior_artifact("experiment/")` 返回当前 `stage-10/experiment` | ✅ |
| C-3 | 文件读取 | `experiment/main.py` 读取当前交付 | ✅ |
| C-4 | 文件路径 | `_find_prior_file` 同样排除归档 | ✅ |
| C-5 | 版本快照 | `stage-13_v1` 仍被识别 | ✅ |
| C-6 | 新阶段优先 | `stage-11` 优先于 `stage-10` | ✅ |
| C-7 | 无规范目录 | 仅归档时返回 `None` | ✅ |
| C-8 | 回归 | 定向 8 passed；fabrication 18 passed；executor 212 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5（research→finalize） |
| verify-anchor | 锚点全真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-269，digest_bound=1） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |
