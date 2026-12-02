---
id: arc-stage10-monitor-input-contract-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-02
depends: [arc-stage10-monitor-input-contract-IMPLEMENTATION]
upstream: arc-stage10-monitor-input-contract-IMPLEMENTATION
---

# 检查表：Stage 10 monitor 输入契约（P-261）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 文档顺序 builder | `(dataset, config=None)` 被正确调用，探针出现 `monitor_inputs:*` | ✅ |
| C-2 | legacy 顺序 | `(config, dataset)` 仍可工作 | ✅ |
| C-3 | 多 builder 优先级 | monitor 所属模块最后合并，派生 controls 不被 config 零填充覆盖 | ✅ |
| C-4 | stem 归一化 | `_module_file` 的 `.py` 与 modules stem 正确匹配 | ✅ |
| C-5 | fit + score | builder 结果同时用于 `fit_calibration` 与 `score` | ✅ |
| C-6 | hook 双路径 | 接受关键字时传子集；否则并入 dataset 位置调用 | ✅ |
| C-7 | 空 score 硬失败 | 空数组 → 硬失败；`repair_issues` 含 builder/派生键/非常数提示 | ✅ |
| C-8 | 提示强化 | 第 12 条含覆盖所有键、从 X 派生、禁止零填充、非空非常数 | ✅ |
| C-9 | 跳过修复诊断 | 无 LLM / 目标缺失时有 warning | ✅ |
| C-10 | B 站定向 | 所有 monitor 出现 `source=builder`；`OutputVolatilityMonitor` 通过（std=0.9963） | ✅ |
| C-11 | 定向测试 | 32 passed | ✅ |
| C-12 | 回归测试 | 231 passed | ✅ |
| C-13 | executor | `-k "code_generation"` 3 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5（research→finalize） |
| verify-anchor | 12 真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-261，digest_bound=1） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |
