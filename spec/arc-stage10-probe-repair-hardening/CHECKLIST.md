---
id: arc-stage10-probe-repair-hardening-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-01
depends: [arc-stage10-probe-repair-hardening-IMPLEMENTATION]
upstream: arc-stage10-probe-repair-hardening-IMPLEMENTATION
---

# 检查表：探针修复回路加固（P-243）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | H-1 运行期异常 | repair 文本保留 `RuntimeError: ...` 与 traceback，不含「No module-level training entry」 | ✅ |
| C-2 | H-1 缺训练入口 | `error == MISSING_TRAIN_ENTRY` → 文本要求 `train_model(config, dataset)` | ✅ |
| C-3 | H-1 data_entry 不变 | 文本仍含 `get_dataset(config)` 与条件性 `train_model` | ✅ |
| C-4 | H-2 截断重试接线 | 修复回复走 `_request_repair_response(max_tokens=_code_max_tokens)` | ✅ |
| C-5 | H-4 命名块 | 目标块被接受；目标缺失/多块歧义 → 空串 | ✅ |
| C-6 | H-4 不误写 | 空串时跳过写回与重探针，仅记 warning | ✅ |
| C-7 | 探针判据不变 | 原有 13 例全绿 | ✅ |
| C-8 | 测试总数 | 17 passed | ✅ |
| C-9 | 受影响回归 | entrypoint/evidence/truncation/module-extraction/boundary 五套 127 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档） |
| step-gate | 5/5 |
| verify-anchor | 10 真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch，digest_bound=1） |
| console_gen | 一致 |
| repo_stats | 一致（代码 386 文件 / 112147 行；测试 221 / 61911；P 批次 239） |
| pre-commit | 10/10 |
