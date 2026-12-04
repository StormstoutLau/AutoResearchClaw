---
id: arc-academic-reasoning-roadmap-CHECKLIST
type: design
version: 1.5
status: accepting
date: 2026-12-04
depends: [arc-academic-reasoning-roadmap-IMPLEMENTATION]
upstream: arc-academic-reasoning-roadmap-IMPLEMENTATION
---

# 检查表：学术推理规范补齐路线

## 1. 登记核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | P-272 登记 | PROGRESS 行存在，链接本 spec | ✅ |
| C-2 | P-273 登记 | 同上 | ✅ |
| C-3 | P-274 登记 | 同上 | ✅ |
| C-4 | P-275 登记 | 同上 | ✅ |
| C-5 | 实施状态 | P-272、P-273、P-274、P-275 已实施 | ✅ |
| C-6 | session | 每批 5/5，digest 绑定 | ✅ |
| C-7 | v1.1 升级登记 | DESIGN 含 D-275-6..8；IMPLEMENTATION 含正文断言文件与测试 | ✅ |

## 2. 实施后验收

| 批次 | 验收要点 | 结果 |
|---|---|---|
| P-272 | 三个独立评审 JSON + 聚合裁决 + Stage 19 兼容 | ✅ 已实施（19 tests passed） |
| P-273 | issue 分类、受控回退、vN 轮次、收敛判据 | ✅ 已实施（18 tests passed） |
| P-274 | 分支隔离、选择器、关闭时零行为变化 | ✅ 已实施（9 tests passed） |
| P-275 | claim-evidence 表、探索/确证标签、反例、统计块；v1.1 正文断言 `paper_claims.jsonl` 与 AR-01..08 复用（仍只警告） | ✅ 已实施（10 tests passed） |

## 3. 门禁

| 门禁 | 结果 |
|---|---|
| P-272 定向测试 | 19 passed（`tests/test_review_panel.py` + `tests/test_reviewer_llm.py`） |
| P-273 定向测试 | 18 passed（`tests/test_review_backflow.py`） |
| P-273 相关回归 | 100 passed（含 runner/review/boundary） |
| P-274 定向测试 | 9 passed（`tests/test_branches.py`） |
| P-274 相关回归 | 84 passed（含 runner 46 / review / boundary / config） |
| P-275 定向测试 | 10 passed（`tests/test_reasoning_constraints.py`） |
| P-275 相关回归 | 216 passed（claim spine/policy/hooks/boundary 124 + stages 92） |
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | P-272、P-273 session 5/5 |
| verify-anchor | 全部锚点真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-273，digest_bound=1） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--write` 后 `--check`） |
| pre-commit | 全绿 |
