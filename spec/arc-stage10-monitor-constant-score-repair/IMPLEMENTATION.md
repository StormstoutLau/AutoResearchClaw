---
id: arc-stage10-monitor-constant-score-repair-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: [arc-stage10-monitor-constant-score-repair-DESIGN]
upstream: arc-stage10-monitor-constant-score-repair-DESIGN
---

# 实施：Stage 10 monitor 常数分数修复（P-298）

## 1. 改动

| 文件 | 变更 |
|---|---|
| `researchclaw/pipeline/integration_probe.py` | `repair_issues` 增加 `monitor:*` + `is constant` 分支：点名 enumerate 下标切片错误与绝对时间下标写法 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | `PROBE_REPAIR_ROUNDS` 2 → 3，注释记录 p297 的串行暴露链 |
| `tests/test_integration_probe.py` | 新增 1 例：常数分数提示包含 `absolute time index` 与 `delta_test[t - w + 1 : t + 1]` |
| `tests/test_probe_layers.py` | 新增 2 例：第 3 轮仍允许、3 轮后停止 |
| `tests/test_stage10_probe_report.py` | 更新既有预算用例：round 2 允许、round 3 拒绝 |

## 2. 行为

- `monitor:X: score() is constant (std=0)` → 修复提示说明 `for i, t in enumerate(test_idx)` 中用 `i` 切片会读到校准段，要求改为 `delta_test[t - w + 1 : t + 1]`，仅预热步填 0。
- 探针连续暴露第三个失败文件时仍有一轮修复预算；第 3 轮后照旧停止并写诊断。

## 3. 验证

- 定向 66 passed（`test_integration_probe` + `test_probe_layers` + `test_stage10_probe_report`）。
- 相关回归 417 passed（`-k "stage10 or codegen or probe or validator or entrypoint or monitor"`）。

## 4. 边界

- 不自动改写生成代码；不改变探针逐 monitor 失败即停的结构；空数组提示与分层判定不变。
