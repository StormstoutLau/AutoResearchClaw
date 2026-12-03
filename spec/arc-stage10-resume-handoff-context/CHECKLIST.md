---
id: arc-stage10-resume-handoff-context-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-03
depends: [arc-stage10-resume-handoff-context-IMPLEMENTATION]
upstream: arc-stage10-resume-handoff-context-IMPLEMENTATION
---

# 检查表：Stage 10 上下文压缩与结构化续跑（P-266）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | handoff 派生 | Stage 10 后生成 `handoff.json`，含 completed/pending/failed_attempts | ✅ |
| C-2 | 事实边界 | `failed_attempts` 无 issue 字段，序列化不含报错原文 | ✅ |
| C-3 | 可重建 | 删除后由 `steps.jsonl` 重新写出等价文档 | ✅ |
| C-4 | 续跑命中 | done + 摘要一致 → 复用磁盘文件，不调用模型 | ✅ |
| C-5 | cache miss | inputs/prompt_version/code_version/磁盘任一变化 → 重新生成 | ✅ |
| C-6 | 阈值压缩 | 超 `0.7×budget` → 依赖降级签名，写 `context_budget.json` | ✅ |
| C-7 | thrashing guard | 压缩后仍超预算 → `context_overflow` 显式失败 | ✅ |
| C-8 | 回归 | 定向 97 passed；`test_rc_executor` 212 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5（research→finalize） |
| verify-anchor | 锚点全真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-266，digest_bound=1） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |
