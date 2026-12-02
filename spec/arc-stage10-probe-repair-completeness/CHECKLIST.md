---
id: arc-stage10-probe-repair-completeness-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-02
depends: [arc-stage10-probe-repair-completeness-IMPLEMENTATION]
upstream: arc-stage10-probe-repair-completeness-IMPLEMENTATION
---

# 检查表：Stage 10 探针修复范围与数据入口完整性（P-262）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 磁盘合并 | `_experiment_sources` 返回磁盘模块与内存文件的并集，内存优先 | ✅ |
| C-2 | 修复目标 | probe 指向 `data.py` 时可解析为修复目标，不再因 `files` 只有 main.py 而跳过 | ✅ |
| C-3 | 修复上下文 | 修复提示包含磁盘上的全部模块 | ✅ |
| C-4 | 截断检测 | 无 return 的 `get_dataset` 被 `check_entry_completeness` 命中并指出文件/函数 | ✅ |
| C-5 | 嵌套排除 | 嵌套函数内的 return 不算入口返回值 | ✅ |
| C-6 | 修复环接入 | `has no return` 进入 critical 列表；修复后仍存在则在探针前 `entry_contract` 硬失败 | ✅ |
| C-7 | 修复提示 | `dataset_none` 文本含"返回 None / 截断 / X 与 y_next" | ✅ |
| C-8 | B 站真实产物 | 截断的 `data.py` 被新检查命中 | ✅ |
| C-9 | 定向测试 | 37 passed | ✅ |
| C-10 | 契约回归 | 75 passed | ✅ |
| C-11 | executor | `-k "code_generation"` 3 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5（research→finalize） |
| verify-anchor | 12 真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch P-262，digest_bound=1） |
| console_gen | 一致（`--check`） |
| repo_stats | 一致（`--write` 后） |
| pre-commit | 全绿 |
