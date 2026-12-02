---
id: arc-stage10-probe-repair-completeness-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-02
depends: [arc-stage10-probe-repair-completeness-DESIGN]
upstream: arc-stage10-probe-repair-completeness-DESIGN
---

# 实施：Stage 10 探针修复范围与数据入口完整性（P-262）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/integration_probe.py` | 新增 `check_entry_completeness` / `_function_has_return`（AST 检查白名单数据入口的 return，排除嵌套函数）；`repair_issues` 新增 `dataset_none` 可操作提示 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 新增 `_experiment_sources`（磁盘 ∪ 内存）；完整性警告进入 deep-quality 关键问题；探针前 `entry_contract` 硬门；probe 修复目标与上下文改用合并源 |
| `tests/test_entry_completeness.py` | 5 例：截断入口命中、完整入口通过、嵌套 return 不计、`dataset_none` 提示、磁盘模块合并 |

## 2. 实现要点

- **合并源**：`_experiment_sources` 先读 `exp_dir/*.py`，再用内存 `files` 覆盖；磁盘是 probe 的真实输入。
- **修复目标**：`_probe_target = next(name for name in _probe.files if name in _probe_sources)`；修复后同时更新 `files` 与 `_probe_sources`，并写回磁盘。
- **完整性检查**：仅检查模块级 `get_/load_/make_/build_*dataset`；`_function_has_return` 跳过嵌套 `def`/`lambda`/`class`，避免辅助函数的 return 误判。
- **修复环**：`"has no return"` 加入 `_DEEP_CRITICAL_KEYWORDS`；初始与修复后都调用 `check_entry_completeness`。
- **前置硬门**：smoke 通过后用 `_probe_sources` 复查；仍缺 return 时记录 `entry_contract` gate 并返回 `hard_contract`，错误文本包含文件与函数。
- **提示**：`dataset_none` 明确"返回 None 通常是文件截断，必须返回含 X/y_next 的映射"。

## 3. 测试

- `python -m pytest tests/test_entry_completeness.py tests/test_integration_probe.py tests/test_monitor_input_contract.py -q` → **37 passed**。
- `python -m pytest tests/test_codegen_truncation.py tests/test_entrypoint_contract.py tests/test_data_entry_contract.py tests/test_train_entry_contract.py -q` → **75 passed**。
- `python -m pytest tests/test_rc_executor.py -q -k "code_generation"` → **3 passed**。

### B 站真实产物复验

下载 b12 失败的 `stage-10/experiment/data.py`（381 行，在 `train_fraction` / `cal_fraction` 后中断），调用新检查：

```text
[data.py] data entry 'get_dataset' has no return statement — the file is likely truncated;
`get_dataset(...)` must return a mapping with 'X' (2-D, T>=64 rows) and 'y_next' (length T)
```

即新的静态检查可在探针前命中本次真实失败，而不是只报 `dataset_none`。

## 4. 边界

- 未修改探针白名单、层分类与既有 exit_class；新增的 `entry_contract` 仅用于截断入口。
- 未重跑完整 Stage 10-12；合并后另行执行 B 站验收。
- 未修 monitor 算法、数值正确性与 `ShapeDriftFrechetMonitor._to_numpy`。
