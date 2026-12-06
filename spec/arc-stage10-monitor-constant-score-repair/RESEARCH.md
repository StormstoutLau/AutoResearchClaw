---
id: arc-stage10-monitor-constant-score-repair-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: []
upstream: null
---

# 调研：Stage 10 monitor 常数分数修复（P-298）

## 1. 现象

B 站 run `g7-baseline-p297`（2026-12-06）：

- `EXIT=65`，9514.1s，失败信息 `integration probe failed: monitor:HiddenStateTauKLMonitor: AssertionError: HiddenStateTauKLMonitor.score() is constant (std=0)`；
- 探针已通过 `import_modules`、`data:get_dataset`、`dataset_shape`、`train:train_model` 与两个 monitor；
- 探针修复轮 1 用于 `data.py`，轮 2 用于 `methods_adjoint.py`，随后才暴露 `methods_base.py` 的常数分数，预算已耗尽。

## 2. 现有机制

| ID | 事实 | 证据 |
|---|---|---|
| F-1 | 探针失败按 `ProbeResult.files` 每轮修一个文件，预算由 `PROBE_REPAIR_ROUNDS` 固定 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L147-L164) |
| F-2 | `repair_issues` 对 `monitor:*` 只有 `returned an empty array` 分支，没有 constant/std=0 分支 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L293-L311) |
| F-3 | 生成代码 `score()` 在 `for i, t in enumerate(test_idx)` 中用 `i` 切片，测试窗口实际取到校准段 | B 站 `stage-10/experiment/methods_base.py:222-250` |
| F-4 | `std=0` 断言在探针 `_check_scores` 中触发，错误文本稳定可匹配 | `probe_report.json` `monitor:HiddenStateTauKLMonitor` |

## 3. 缺口

| ID | 缺口 | 影响 |
|---|---|---|
| G-1 | 常数分数没有可操作的修复提示，模型只看到 AssertionError | 修复轮方向不明，容易继续输出常数 |
| G-2 | 连续两个修复成功后才暴露第三个失败目标，2 轮预算不足 | 真正的失败 monitor 没有修复机会 |

## 4. 验收（调研层）

| ID | 判据 |
|---|---|
| A-1 | 失败链有探针步骤表、修复轮日志与生成代码锚点 |
| A-2 | 常数分数缺陷与预算耗尽可分别映射到函数 |
| A-3 | 与 P-261（空数组）、P-250（constant 分类）边界清晰 |
