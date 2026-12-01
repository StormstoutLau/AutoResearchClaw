---
id: arc-stage10-probe-contract-hardening-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-01
depends: [arc-stage10-probe-contract-hardening-IMPLEMENTATION]
upstream: arc-stage10-probe-contract-hardening-IMPLEMENTATION
---

# 检查表：探针契约边界收口（P-244）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | H-3 非有限判定 | `non-finite`/`nan` 命中；缺入口/超时不命中 | ✅ |
| C-2 | H-3 重试 | 非有限失败调用两次，第二次为准，`raw.retry_of` 有首次失败 | ✅ |
| C-3 | H-3 不重试结构失败 | `dataset_none` 只调用一次 | ✅ |
| C-4 | H-5 配置默认 | `ExperimentConfig().probe_min_samples == 64` | ✅ |
| C-5 | H-5 配置覆盖/下限 | 32 → 32；0 → 1 | ✅ |
| C-6 | H-5 调用点接线 | 初始与重探针均传 `config.experiment.probe_min_samples` | ✅ |
| C-7 | H-6 history | 3 参 monitor 收到非空 history，probe ok | ✅ |
| C-8 | H-7 导入失败 | 坏模块 → `import_modules` 且候选含 `broken.py` | ✅ |
| C-9 | H-8 文案归因 | `(config)` 内部 AttributeError 保留原文，无 `(window)` 文案 | ✅ |
| C-10 | H-9 slotted config | `__slots__` Config 下 probe ok | ✅ |
| C-11 | 测试总数 | probe 24 passed + config 32 passed = 56 passed | ✅ |
| C-12 | 边界守卫 | S-064 随 `_run_probe_once` 更新，boundary 17 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档） |
| step-gate | 5/5 |
| verify-anchor | 10 真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch，digest_bound=1） |
| console_gen | 一致 |
| repo_stats | 一致（代码 386 文件 / 112234 行；测试 221 / 62060；P 批次 240） |
| pre-commit | 10/10 |
