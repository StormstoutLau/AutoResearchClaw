---
id: arc-stage10-research-evidence-gate-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-stage10-research-evidence-gate-IMPLEMENTATION]
upstream: arc-stage10-research-evidence-gate-IMPLEMENTATION
---

# 检查表：P-312

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 形态校验 | ≥2 来源、≥1 T1、日期/验证/降级字段逐项可报 | ✅ |
| C-2 | fail-closed | 空证据且无降级被拒绝 | ✅ |
| C-3 | 生产者 | 代码检索结果转 T3 证据并保留 degradation | ✅ |
| C-4 | 落盘 | `stage-10/research_evidence.json` 写入且可读回 | ✅ |
| C-5 | 不阻断现有 run | 本批仅告警（D-312-4） | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p312_research_evidence.py` | 8 passed |
| 相关回归（evidence/stage10/codegen） | 199 passed |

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
