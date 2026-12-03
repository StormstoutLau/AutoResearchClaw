---
id: arc-academic-reasoning-roadmap-CHECKLIST
type: design
version: 1.1
status: pending
date: 2026-12-03
depends: [arc-academic-reasoning-roadmap-IMPLEMENTATION]
upstream: arc-academic-reasoning-roadmap-IMPLEMENTATION
---

# 检查表：学术推理规范补齐路线（登记批）

## 1. 登记核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | P-272 登记 | PROGRESS 行存在，status=planned，链接本 spec | ✅ |
| C-2 | P-273 登记 | 同上 | ✅ |
| C-3 | P-274 登记 | 同上 | ✅ |
| C-4 | P-275 登记 | 同上 | ✅ |
| C-5 | 未实施 | 无代码改动；四份文档均写明未实施 | ✅ |
| C-6 | session | 每批 5/5，digest 绑定 | ✅ |
| C-7 | v1.1 升级登记 | DESIGN 含 D-275-6..8；IMPLEMENTATION 含正文断言文件与测试 | ✅ |

## 2. 实施后验收（各自批次另填）

| 批次 | 验收要点 |
|---|---|
| P-272 | 三个独立评审 JSON + 聚合裁决 + Stage 19 兼容 |
| P-273 | issue 分类、受控回退、vN 轮次、收敛判据 |
| P-274 | 分支隔离、选择器、关闭时零行为变化 |
| P-275 | claim-evidence 表、探索/确证标签、反例、统计块；v1.1 正文断言 `paper_claims.jsonl` 与 AR-01..08 复用（仍只警告） |

## 3. 门禁（登记批）

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 4 个 session 各 5/5 |
| verify-anchor | 全部锚点真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-272..P-278，digest_bound=7） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |
