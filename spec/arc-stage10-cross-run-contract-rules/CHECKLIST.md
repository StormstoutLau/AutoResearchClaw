---
id: arc-stage10-cross-run-contract-rules-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-06
depends: [arc-stage10-cross-run-contract-rules-IMPLEMENTATION]
upstream: arc-stage10-cross-run-contract-rules-IMPLEMENTATION
---

# 检查表：Stage 10 跨轮契约规则与构造签名提示（P-301）

## 1. 功能核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 构造签名提示 | p298 形态失败 → 文本含 `cls(config, model, dataset)` 与 `derived from \`config\`` | ✅ |
| C-2 | 不误伤 | `score() is constant` 不含 “wrong order” | ✅ |
| C-3 | 固定规则 | 无 lessons 时仍返回数据入口/monitor/改名/入口规则 | ✅ |
| C-4 | 跨轮摘要 | 兄弟 run 的 `stage_num == 10` 条目进入摘要，非 10 阶段条目被过滤 | ✅ |
| C-5 | 空 run_dir | 返回空串，不注入 | ✅ |
| C-6 | 入口骨架 | 含 `def main(`、`def _registry(`、`__main__` 守卫与 METRIC_DEF 行 | ✅ |
| C-7 | 回归 | 定向 49 passed（新增 6）；相关 457 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 通过 |
| step-gate | 5/5 |
| verify-anchor | 锚点真实 |
| backflow-audit | 0 |
| step_enforce | digest_bound=1 |
| console_gen | 一致 |
| repo_stats | 一致 |
| pre-commit | 全绿 |
