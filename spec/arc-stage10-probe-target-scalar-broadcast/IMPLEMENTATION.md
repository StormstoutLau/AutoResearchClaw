---
id: arc-stage10-probe-target-scalar-broadcast-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: [arc-stage10-probe-target-scalar-broadcast-DESIGN]
upstream: arc-stage10-probe-target-scalar-broadcast-DESIGN
---

# 实施：探针修复目标与标量广播（P-291）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/integration_probe.py` | 新增 `_TRACEBACK_FILE_RE`、`_traceback_module_files`；`_run_probe_once` 前置 traceback 模块；`repair_issues` 增加标量 reshape 广播提示 |
| `tests/test_integration_probe.py` | 新增 2 例：异常模块成为修复目标、标量 reshape 提示 |
| `spec/arc-stage10-probe-target-scalar-broadcast/` | 本批四文档 |

## 2. 实现要点

- **D-291-1**：`_traceback_module_files` 只读取最后一个失败步骤的 traceback；用 `Path(raw).resolve().relative_to(exp_dir)` 过滤探针临时脚本与外部路径，排除 `main.py`，最内层帧优先。`_run_probe_once` 将结果去重前置到 `files`，Stage 10 原有 `_probe_target` 选择逻辑无需改动。
- **D-291-2**：`repair_issues` 在 traceback 追加前插入分支，提示两种广播写法（`np.full(dim, value)` 与 `np.log(np.expm1(np.full(dim, tau)))`），并明确禁止对标量 `.reshape(dim)`。
- 历史行为：无 traceback 的 `data_entry` / 缺入口 / 超时 / `probe_error` 步骤不命中新逻辑。

## 3. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_integration_probe.py` | 38 passed（新增 2） |
| `tests/test_probe_layers.py` | 13 passed |
| `tests/test_stage10_probe_report.py` | 3 passed |
| 定向合计 | **54 passed** |

## 4. 边界

- 只修正「修复目标」与「修复提示」，不保证一次修复成功；若 LLM 仍改写失败，Stage 10 仍按既有 stop-loss 失败。
- 未改生成提示词与蓝图；未自动改写任何生成代码。
