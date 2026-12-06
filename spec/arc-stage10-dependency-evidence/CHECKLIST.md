---
id: arc-stage10-dependency-evidence-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-stage10-dependency-evidence-IMPLEMENTATION]
upstream: arc-stage10-dependency-evidence-IMPLEMENTATION
---

# 检查表：P-309

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 包名匹配 | 计划中的已安装包被识别，未安装的不出现 | ✅ |
| C-2 | 签名证据 | 输出含版本、Summary、AST 签名 | ✅ |
| C-3 | 预算约束 | 超长时截断 | ✅ |
| C-4 | 无副作用 | 不 import 被检查模块 | ✅ |
| C-5 | 空输入安全 | 未提及/无匹配返回空串 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p309_dependency_evidence.py` | 5 passed |
| 相关回归（stage10/codegen/dependency） | 143 passed |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 待运行 |
| step-gate | 待运行 |
| verify-anchor | 待运行 |
| backflow-audit | 待运行 |
| step_enforce | 待运行 |
| console_gen | 待运行 |
| repo_stats | 待运行 |
| pre-commit | 待运行 |
