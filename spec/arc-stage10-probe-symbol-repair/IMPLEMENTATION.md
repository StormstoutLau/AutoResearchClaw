---
id: arc-stage10-probe-symbol-repair-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-probe-symbol-repair-DESIGN]
upstream: arc-stage10-probe-symbol-repair-DESIGN
---

# 实施：P-311 改动清单

## 1. 代码

`researchclaw/pipeline/stage_impls/_code_generation.py`：

- 新增 `_probe_symbols_for_target(probe, target)`：从 `probe.code` 取符号，校验 `probe.target`；
- 新增 `_replace_symbol(source, symbol, replacement)`：AST 行范围替换 + `_is_parseable`；
- 新增 `_probe_symbol_repair(...)`：请求单个定义并调用替换；
- 探针修复循环在块编辑之后、整文件兜底之前插入单定义修复。

## 2. 测试

`tests/test_p311_probe_symbol_repair.py`（3 例）：

- 只替换目标类，其他定义保留且可编译；
- 未知符号 / 名字不匹配 / 语法错误均返回 None；
- 仅在 `probe.target` 匹配时返回符号。

## 3. 验证

- 定向 3 passed；相关回归 173 passed。
- 门禁：dc / step-gate / verify-anchor / backflow / step_enforce / console / repo_stats / pre-commit。
