---
id: arc-stage10-filename-echo-compile-gate-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-03
depends: [arc-stage10-filename-echo-compile-gate-IMPLEMENTATION]
upstream: arc-stage10-filename-echo-compile-gate-IMPLEMENTATION
---

# 检查表：Stage 10 文件名回显与 compile 校验缺口（P-268）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 裸文件名剥离 | 首行 `data.py` 被移除后再校验 | ✅ |
| C-2 | 标记形态 | `# filename:` / `# file:` / `filename:` / `file:` 均被移除 | ✅ |
| C-3 | 真实代码不动 | `from __future__ ...` 等正常首行保持不变 | ✅ |
| C-4 | 多文件修复 | `_extract_multi_file_blocks` 输出的每个文件已剥离回显 | ✅ |
| C-5 | 单文件提取 | `_extract_single_file_code` 返回的代码不以文件名为首行 | ✅ |
| C-6 | compile 判红 | 错位 `__future__` 被 `validate_syntax` / `_is_parseable` / `_valid_single_file` 拒绝 | ✅ |
| C-7 | 模块边界 | 生成代码 compile 失败抛 `ModuleExtractionError(syntax_error)` | ✅ |
| C-8 | 回归 | 定向 32 passed；相关 90 passed；validator/executor 318 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5（research→finalize） |
| verify-anchor | 锚点全真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-268，digest_bound=1） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |
