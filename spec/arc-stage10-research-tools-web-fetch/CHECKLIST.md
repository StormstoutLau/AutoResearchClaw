---
id: arc-stage10-research-tools-web-fetch-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-stage10-research-tools-web-fetch-IMPLEMENTATION]
upstream: arc-stage10-research-tools-web-fetch-IMPLEMENTATION
---

# 检查表：P-313

## 1. 功能

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | T1/T2 来源 | arXiv/OpenAlex 标 T1、Crossref 标 T2，含 ref 与日期 | ✅ |
| C-2 | 聚合阈值 | 去重后 ≥2 独立 ref 才成 claim，否则降级 | ✅ |
| C-3 | 降级链 | 失败、空结果、零调用均落 tool/reason/fallback | ✅ |
| C-4 | WebFetch 安全 | 非 https 与私网/保留地址被拒，正文截断 | ✅ |
| C-5 | 阻断策略 | research_tools claims 有问题 → 阻断；T3-only 代码检索证据与空 claims 仅告警 | ✅ |

## 2. 测试

| 套件 | 结果 |
|---|---|
| `tests/test_p313_research_tools.py` | 14 passed |
| 相关回归（research/evidence/tool_loop） | 164 passed, 8 skipped |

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
