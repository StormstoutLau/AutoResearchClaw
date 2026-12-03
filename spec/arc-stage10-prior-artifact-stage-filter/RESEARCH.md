---
id: arc-stage10-prior-artifact-stage-filter-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-filename-echo-compile-gate-IMPLEMENTATION]
upstream: arc-stage10-filename-echo-compile-gate-IMPLEMENTATION
---

# 调研：Stage 12 读取归档实验目录（P-269）

## 1. 现场事实（B 站 b18）

| 事实 | 证据 |
|---|---|
| Stage 10 首次全绿：7 个门全 pass，3,834.5s；probe 的 4 个 monitor 全部 ok 且 std>0 | 站上 `stage-10/{stage_health,gate_report,integration_probe}.json` |
| Stage 11 通过（53.1s） | 站上 `b18-stage10-12-p268.log` |
| Stage 12 失败 7.5s：`Experiment failed with zero real metrics` | 站上 `stage-12/stage_health.json` |
| 运行错误：`AttributeError: module 'data' has no attribute 'get_data_bundle'` | 站上 `stage-12/runs/run-1.json` |
| Stage 12 sandbox 项目与当前 `stage-10/experiment` 不同：data.py 3,936 B（当前 12,472 B）、多出 `adjoint_monitors.py` 29,938 B | 站上 `stage-12/runs/sandbox/_project_1/` |
| sandbox 与 `stage-10.p242-data-entry-fail/experiment` **逐文件大小完全一致**（adjoint 29938 / config 20087 / data 3936 / evaluate 19197 / main 6573 / models 20896 / monitors 23130） | 站上两目录 `ls -l` 对比 |

## 2. 代码根因

| 事实 | 证据 |
|---|---|
| `_read_prior_artifact` 用 `run_dir.glob("stage-*")` 收集候选，再按名称倒序 | [\_helpers.py](../../researchclaw/pipeline/_helpers.py#L410) |
| `stage-*` 同时匹配 `stage-10.bak-p242`、`stage-10.p242-data-entry-fail`、`stage-12.bak-p192` 等归档 | 站上 `ls -d stage-*` |
| 倒序后 `stage-10.p242-data-entry-fail` 排在 `stage-10` 之前，`experiment/` 因此取到旧项目 | 站上目录排序实测 |
| `_find_prior_file` 使用同一 glob 与排序，存在同样问题 | [\_helpers.py](../../researchclaw/pipeline/_helpers.py#L437) |

## 3. 影响

1. Stage 12 首次真正执行时跑的是 12-01 的旧实验代码，零指标失败与当前交付无关。
2. 所有依赖 `_read_prior_artifact` / `_find_prior_file` 的下游阶段都可能读到归档目录。
3. 只要运行目录里存在 `.bak-*` 或 `.p242-*` 归档，风险就存在。

## 4. 结论

prior-artifact 查询必须只接受规范阶段目录 `stage-<数字>` 与版本快照 `stage-<数字>_v<数字>`；归档目录一律排除。

## 5. 非目标

- 不改 `_stage_sort_key` 的版本优先级语义。
- 不改其他模块的 `glob("stage-*")` 调用点（本批只修 prior-artifact 两个入口）。
- 不在本批重跑完整 Stage 10-12。

## 6. 验收

| ID | 判据 |
|---|---|
| A-1 | 存在 `stage-10` 与 `stage-10.bak-*` / `stage-10.p242-*` 时，选择 `stage-10` |
| A-2 | 文件读取与目录读取（`experiment/`）行为一致 |
| A-3 | `_find_prior_file` 同样排除归档 |
| A-4 | `stage-13_v1` 等版本快照仍被识别 |
| A-5 | 只有归档目录时返回 `None`，不回退到归档 |
| A-6 | 定向与相关回归全绿 |
