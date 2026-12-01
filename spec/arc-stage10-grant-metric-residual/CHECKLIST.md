---
id: arc-stage10-grant-metric-residual-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-01
depends: [arc-stage10-grant-metric-residual-IMPLEMENTATION]
upstream: arc-stage10-grant-metric-residual-IMPLEMENTATION
---

# 检查表：Grant 内容哈希与 W2 残项（P-256 / R-253c + R-253d）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 写前记录 | `write_grant.json` 含允许路径与 sha256；attempt 写入 | ✅ |
| C-2 | 越界拒绝 | `../evil.py` → `GrantDenied(path_outside_root)`，不落盘 | ✅ |
| C-3 | 哈希不符 | 内容变化且未刷新 grant → `digest_mismatch` + `grant_denied.jsonl` | ✅ |
| C-4 | 篡改/缺失 | `verify_grant` 检出 mismatch/missing 并记 denied | ✅ |
| C-5 | 修复批次 | 两个连续 `granted_write_files` 可刷新 grant，最终 verify 通过 | ✅ |
| C-6 | METRICS_JSON 提示 | main.py 提示含 metric/value/n_eval/per_condition/source | ✅ |
| C-7 | builder 提示 | 生成提示含 `build_monitor_inputs` | ✅ |
| C-8 | canary | 零指标+零 baseline：缺 canary → missing；零/NaN → zero；非零 → warn | ✅ |
| C-9 | 条件数 | expected 3 / per_condition 2 → `metric_condition_count` | ✅ |
| C-10 | Stage 11 期望 | `metric_expectation.json` 含 metric/direction/baseline/canary/conditions | ✅ |
| C-11 | Stage 12 复算 | stdout 第二解析与主指标不一致 → `metric_recompute_mismatch` | ✅ |
| C-12 | 证据门接入 | 提供 metrics 时失败映射为 `metric_contract_<code>`；未提供保持原行为 | ✅ |
| C-13 | 定向测试 | 97 passed；Stage 10 回归 130；executor 212；metric parser/scan 30 | ✅ |
| C-14 | B 站演练 | R1/R3/R4/R9 未执行（P-255，需部署环境） | ⏳ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5 |
| verify-anchor | 全真实（0 硬性） |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch，digest_bound=1） |
| console_gen | 一致 |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |
