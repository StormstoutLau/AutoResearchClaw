---
id: arc-capability-gap-register-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-07
depends: [arc-capability-gap-register-IMPLEMENTATION]
upstream: arc-capability-gap-register-IMPLEMENTATION
---

# 检查表：能力缺口登记（P-305）

## 1. 完整性核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 本会话实测缺口已登记 | C-3、B-1、B-3、A-3、A-4 均有日志/代码证据 | ✅ |
| C-2 | 已调研未执行项已登记 | A-1、A-2、A-5、A-6、A-7、C-1、C-2、D-1 均在表内 | ✅ |
| C-3 | 既有 pending 批次已列出 | P-295 S-1..S-5 以 D-2 登记 | ✅ |
| C-4 | 每条缺口有批次归属 | DESIGN 路线表覆盖 A/B/C/D 全部条目 | ✅ |
| C-5 | 零代码边界 | 本批未修改运行时代码与测试 | ✅ |

## 2. 门禁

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
