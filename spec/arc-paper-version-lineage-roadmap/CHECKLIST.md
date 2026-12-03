---
id: arc-paper-version-lineage-roadmap-CHECKLIST
type: design
version: 1.1
status: pending
date: 2026-12-04
depends: [arc-paper-version-lineage-roadmap-IMPLEMENTATION]
upstream: arc-paper-version-lineage-roadmap-IMPLEMENTATION
---

# 检查表：论文版本控制与血缘审计（登记批）

## 1. 登记核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | P-276 登记 | PROGRESS 行存在，status=planned，链接本 spec | ✅ |
| C-2 | P-277 登记 | 同上 | ✅ |
| C-3 | 未实施 | 无代码改动；四份文档均写明未实施 | ✅ |
| C-4 | 边界 | P-276 不实现评审返修；P-277 不接硬门禁 | ✅ |
| C-5 | session | 每批 5/5，digest 绑定 | ✅ |
| C-6 | v1.1 升级登记 | DESIGN 含 D-277-6..8；IMPLEMENTATION 含目录递归与登记失败 | ✅ |

## 2. 实施后验收（各自批次另填）

| 批次 | 验收要点 |
|---|---|
| P-276 | 版本幂等、parent 正确、diff 可读、rollback 不改历史 |
| P-277 | manifest 自动写、LLM Stage 有 ledger、逐文件边、目录递归、登记失败可见、audit 可复现 |

## 3. 门禁（登记批）

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 2 个 session 各 5/5 |
| verify-anchor | 全部锚点真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-272..P-278，digest_bound=7） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |
