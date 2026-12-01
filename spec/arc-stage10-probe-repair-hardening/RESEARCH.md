---
id: arc-stage10-probe-repair-hardening-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-integration-probe-CHECKLIST]
upstream: arc-stage10-integration-probe-CHECKLIST
---

# 调研：探针修复回路加固（H-1/H-2/H-4，P-243）

> **上游**：P-242 异构复审把 9 项发现落档于 [CHECKLIST §5](../arc-stage10-integration-probe/CHECKLIST.md)，用户裁决全部落档、本批先修 3 个修复回路 Major（H-1/H-2/H-4）。

## 1. 问题（三项均有代码锚点与重放方法）

| ID | 失效链 | 后果 |
|---|---|---|
| H-1 | 探针 `run()` 对「无训练入口」和「已有 `train_model` 运行期异常」都返回 `failed_step="train"`（[integration_probe.py](../../researchclaw/pipeline/integration_probe.py) `run()`）；接入层对 `train` **无条件**追加「No module-level training entry matched」提示（[`_code_generation.py`](../../researchclaw/pipeline/stage_impls/_code_generation.py) 探针修复段） | 模型被要求新增重复入口，而不是修 matmul/形状错误；与 C-3「契约提示错位」同型 |
| H-2 | 探针修复直接调用 `_chat_with_prompt(llm, system, user)`，不传 `max_tokens`，绕过同文件 B-28 的 `_request_repair_response`（截断后升级 32768） | 20KB+ 整文件修复在默认档截断 → `compile()` 失败 → 探针不变 → Stage 10 判死，可恢复的截断被当成契约失败（C-6 场景） |
| H-4 | `_extract_named_block(...) or _extract_code_block(...)`：目标命名块缺失时取**任意**首个围栏块写入目标文件 | 模型围栏标错名时，另一文件内容覆写目标；证据门仅在蓝图声明了该文件符号时才兜底 |

## 2. 为什么这三项先修

- 三项都在**修复回路**上：探针本身判据正确（P-241 A-1..A-8、B 站真实产物已验证），但修复轮一旦误诊/截断/误写，会把「可修复」变成「直接 FAILED」，或把错误内容落盘。
- H-1/H-4 直接对应 C-3/C-6 两条既有因果环，属于同一失效家族。
- H-3（NaN 重试）与 H-5..H-9 仍保留在 CHECKLIST §5，顺延后续批次，不在本批范围。

## 3. 关键事实

1. `_extract_named_block` 对「单块无名围栏」仍按 P-231 约定接受为目标文件；H-4 要移除的是**多块歧义时取第一块**的裸回退，不是撤销 P-231 的单块恢复。
2. `_request_repair_response` 已实现「一次截断 → `max(32768, max_tokens)` 重试」，且被同文件其他修复调用点使用；本批只需接线，不新增机制。
3. 探针缺训练入口时的 error 文本固定为 `no white-listed training entry found`（[integration_probe.py](../../researchclaw/pipeline/integration_probe.py) 早退分支），可作为分流判据；运行期异常文本以异常类型开头。

## 4. 非目标

- 不改探针判据、白名单与 D-11 修复轮数。
- 不实现 H-3（NaN 同 seed 重试）、H-5（`min_samples` 接线）、H-6/H-7（测试覆盖）、H-8（`(window)` 文案）、H-9（`__slots__` 守卫）。

## 5. 验收（本批）

| ID | 判据 |
|---|---|
| A-1 | 运行期 `train` 异常的 repair 文本保留原始错误与 traceback，且**不含**「No module-level training entry」 |
| A-2 | 缺训练入口时 repair 文本仍要求 `train_model(config, dataset)` 契约 |
| A-3 | `data_entry` 修复提示行为不变（含 `get_dataset` 与条件性 `train_model`） |
| A-4 | 探针修复回复调用 `_request_repair_response`（`max_tokens=_code_max_tokens`），可复用 32768 截断重试 |
| A-5 | 多块歧义/目标块缺失的回复返回空串，跳过本轮修复；不落裸回退 |
| A-6 | 新增 4 例测试；既有 13 例不回归 |
