---
id: arc-stage10-data-entry-mapping-and-probe-rounds-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-05
depends: [arc-stage10-data-entry-mapping-and-probe-rounds-IMPLEMENTATION]
upstream: arc-stage10-data-entry-mapping-and-probe-rounds-IMPLEMENTATION
---

# 检查表：数据入口返回类型与探针修复预算（P-293）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 本地 dataclass 返回拦截 | `get_dataset` 返回 `Dataset([], [])` → `error/logic` | ✅ |
| C-2 | 字典子类放行 | `class Dataset(dict)` → 不报错 | ✅ |
| C-3 | 映射协议放行 | 定义 `__getitem__/__iter__/__len__` → 不报错 | ✅ |
| C-4 | `Dict[...]` 注解放行 | `-> Dict[str, Any]` → 不报错 | ✅ |
| C-5 | 修复预算 | `rounds=0/1` 可继续，`rounds=2` 返回 `None` | ✅ |
| C-6 | 修复门控 | probe 非 hard、LLM 缺失、目标不在磁盘 → 不进入修复 | ✅ |
| C-7 | 每轮目标重算 | 循环内调用 `_next_probe_repair_round` | ✅ |
| C-8 | gate 记录轮次 | `extra.repair_rounds` | ✅ |
| C-9 | 定向测试 | validator/probe/entry 合计 175 passed | ✅ |

## 2. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档 + PROGRESS） |
| step-gate | 5/5（research design implement verify finalize） |
| verify-anchor | 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（digest_bound=1） |
| console_gen | 一致 |
| repo_stats | 一致 |
| pre-commit | 全绿 |
