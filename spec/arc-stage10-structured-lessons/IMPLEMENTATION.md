---
id: arc-stage10-structured-lessons-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-structured-lessons-DESIGN]
upstream: arc-stage10-structured-lessons-DESIGN
---

# 实施：P-306 改动清单

## 1. 代码

| 文件 | 改动 |
|---|---|
| `researchclaw/evolution.py` | `LessonEntry` 新增四字段与 `from_dict` 兼容；新增 `record_stage_lesson`（含文件/符号/门禁推断） |
| `researchclaw/pipeline/runner.py` | FAILED 与 BLOCKED_APPROVAL 分支写入 lesson，异常降级 |
| `researchclaw/pipeline/code_agent.py` | 硬校验 CRITICAL 后立即记录，gate 取 CRITICAL 的 `[gate]` 前缀，文件取 `_critical_files` |
| `researchclaw/pipeline/stage_impls/_code_generation.py` | 新增 `_run_lessons_summary`；普通修复与探针修复提示注入本 run 摘要 |

## 2. 测试

`tests/test_p306_structured_lessons.py`（6 例）：

- failed 写入结构化字段（files/symbol/gate/repair_action）；
- blocked 记为 warning；
- done / 空错误 / run_dir=None 不写；
- 旧行 `from_dict` 默认值；
- 摘要只取最近 5 条并带 gate/文件；
- 无 run_dir 或无文件时返回空串。

## 3. 验证

- 定向 6 passed；相关回归 295 passed。
- 门禁：dc / step-gate / verify-anchor / backflow / step_enforce / console / repo_stats / pre-commit。

## 4. 边界

不改 `extract_lessons` 的既有输出；新增记录与旧记录可共存。
