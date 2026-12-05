---
id: arc-acp-mode-hardening-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-05
depends: [arc-acp-mode-hardening-IMPLEMENTATION]
upstream: arc-acp-mode-hardening-IMPLEMENTATION
---

# 检查表：ACP 模式专项（P-295）

## 1. 登记核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 架构事实齐全 | RESEARCH 含 F-1..F-7，均有代码锚点 | ✅ |
| C-2 | 风险缺口齐全 | G-1..G-5 均含影响面 | ✅ |
| C-3 | 决策与拆解 | DESIGN 含 D-295-1..5、S-1..S-5 | ✅ |
| C-4 | 零代码 | 本批无运行时代码改动 | ✅ |
| C-5 | 登记行 | PROGRESS 新增 P-295（pending） | ✅ |
| C-6 | 决策流 | 五步 session 完整 | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 通过（四文档） |
| step-gate | 5/5 |
| verify-anchor | 锚点真实 |
| backflow-audit | 0 待回写 |
| step_enforce | digest_bound=1 |
| console_gen | 一致 |
| repo_stats | 一致 |
| pre-commit | 全绿 |
