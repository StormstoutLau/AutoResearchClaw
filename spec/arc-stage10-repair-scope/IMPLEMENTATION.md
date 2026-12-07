---
id: arc-stage10-repair-scope-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-repair-scope-DESIGN]
upstream: arc-stage10-repair-scope-DESIGN
---

# 实施：P-316 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/code_agent.py` | `_critical_files` 正则支持 `:LINE`；`_repair_critical_issues` 复用 `_critical_files`，无点名文件时兜底上限 `MAX_UNSCOPED_REPAIR_FILES=3`；新增 `_load_repair_blueprint`（canonical 优先）；`_parse_blueprint` 仅在两次解析都失败时记录错误 |
| `tests/test_p316_repair_scope.py`（新增） | 8 例：行号格式、无文件名、点名范围、兜底上限、canonical 优先、raw 回退、失败日志一次、成功不记日志 |
| `spec/arc-stage10-repair-scope/` | 本批四文档 |

无新增依赖。

## 2. 行为变化

1. `[data.py:48]` 这类行不再被当作「未点名」，修复范围从 7 个文件降到 2 个。
2. 真无文件名时最多修 3 个文件，并在日志记录裁剪。
3. 修复提示的蓝图契约来自 `stage-10/architecture_spec.yaml`；不再重复解析 48k 原始 YAML。
4. `Blueprint YAML parse error` 只在 sanitize 与 raw 都失败时出现。

## 3. 验证

- 定向 `tests/test_p316_repair_scope.py`：8 passed。
- 修复相关回归（repair / hard_validation / critical / P-314 / P-315）：206 passed。
- 全量 `pytest tests -q`：见 CHECKLIST。
- 门禁：见 CHECKLIST。

## 4. 边界

- 未改 `_conditional_scoping_risks` 的嵌套检测（training.py `mask` 类问题留后续）。
- 未加同类停损；本轮先把单轮成本从 28 分钟降到分钟级。
