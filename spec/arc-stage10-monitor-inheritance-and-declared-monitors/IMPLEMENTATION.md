---
id: arc-stage10-monitor-inheritance-and-declared-monitors-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-05
depends: [arc-stage10-monitor-inheritance-and-declared-monitors-DESIGN]
upstream: arc-stage10-monitor-inheritance-and-declared-monitors-DESIGN
---

# 实施：monitor 继承识别与声明必检（P-294）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/integration_probe.py` | `_monitor_classes` 支持继承与 `fit` 命名；新增 `_class_files`、`_fit_hook`；`run`/`run_probe`/`_run_probe_once` 增加 `expected_monitors`；声明 monitor 不可测时失败 |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 新增 `_blueprint_monitor_names`；两次 `run_probe` 传入蓝图声明的 monitor 类 |
| `tests/test_integration_probe.py` | 新增 2 例：继承 `fit` 的 monitor 可测；声明但不可测 → `failed_step="monitors"` |
| `tests/test_stage10_probe_report.py` | 新增 1 例：蓝图 monitor 名称提取（排除 `Base*`） |
| `spec/arc-stage10-monitor-inheritance-and-declared-monitors/` | 本批四文档 |

## 2. 实现要点

- **D-294-1**：类体必须有本地 `score`；`fit`/`fit_calibration` 可用运行时 `getattr` 取（含继承）；本地 `fit_calibration`/`fit`/`score` 任一为 stub 即排除。
- **D-294-2**：`_fit_hook` 依次尝试 `fit_calibration`、`fit`，都不存在时抛 `AttributeError`，由既有异常路径记为对应 monitor 失败。
- **D-294-3**：`expected_monitors` 仅在非空时传入子进程（`--expected-monitors`），保持 v1 历史调用签名不变；声明类为空仍维持 skip。
- **文件定位**：`_class_files` 按 AST 顶层类名定位，失败时 `files` 指向真实定义文件，便于修复。

## 3. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_integration_probe.py` / `test_stage10_probe_report.py` / `test_probe_layers.py` | 61 passed |
| `tests/test_rc_validator.py` / `test_entry_point_validation.py` | 117 passed |
| 定向合计 | **178 passed** |

## 4. 边界

- 只识别以 `Monitor` 结尾的蓝图类名；其他命名沿用 skip 行为。
- 仅验证 monitor 可构造、可标定、`score()` 非常量；不校验算法正确性。
