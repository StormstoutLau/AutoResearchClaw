---
id: arc-stage10-train-entry-contract-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-01
depends: [arc-stage10-train-entry-contract-IMPLEMENTATION]
upstream: arc-stage10-train-entry-contract-IMPLEMENTATION
---

# 检查表：Stage 10 训练入口契约（P-258）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 缺入口注入 | 蓝图只有 `train_frozen_model` 时，`models.py` 获得 `train_model` 且 `declared_symbols` 可见 | ✅ |
| C-2 | 已声明不重复 | 蓝图已有 `fit_model` 时返回 False，函数列表不重复 | ✅ |
| C-3 | purpose 匹配 | 模块名非 training 但 purpose 含 Training 时仍注入 | ✅ |
| C-4 | 无训练模块 | 只有 `data.py`/`evaluate.py` 时不注入 | ✅ |
| C-5 | 幂等 | 连续两次调用只注入一次 | ✅ |
| C-6 | canonical 落盘 | `_phase1_blueprint` 后重新加载蓝图，`models.py` 含 `train_model` | ✅ |
| C-7 | 提示词 | 规划提示与单文件提示均含 `train_model(config, dataset)` 与 `shape[1]` | ✅ |
| C-8 | B 站定向重生成 | 生成 `train_model` 且探针实际调用；不再报 `no white-listed training entry found` | ✅ |
| C-9 | 剩余失败定位 | 探针在 `train` 内报 `input_size: got 16 expected 4`，属模型内部 GRUCell 维度缺陷 | ✅ |
| C-10 | 定向测试 | 47 passed | ✅ |
| C-11 | Stage 10 回归 | 215 passed | ✅ |
| C-12 | executor/config | 247 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5 |
| verify-anchor | 9 锚点全真实（0 硬性 / 0 软性） |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-257+P-258，digest_bound=2） |
| console_gen | 一致 |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 10 道全绿 |
