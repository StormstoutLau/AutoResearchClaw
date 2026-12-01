---
id: arc-stage10-probe-contract-hardening-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-01
depends: [arc-stage10-probe-repair-hardening-IMPLEMENTATION]
upstream: arc-stage10-probe-repair-hardening-IMPLEMENTATION
---

# 调研：探针契约边界收口（H-3/H-5..H-9，P-244）

> **上游**：P-242 异构复审 [CHECKLIST §5](../arc-stage10-integration-probe/CHECKLIST.md) 落档 9 项发现；P-243 已修 H-1/H-2/H-4。本批收口剩余 1 Major（H-3）与 5 Minor（H-5..H-9）。

## 1. 问题与证据

| ID | 级别 | 问题 | 证据 |
|---|---|---|---|
| H-3 | Major | P-241 裁决「训练出现 NaN（一次）→ 同 seed 重试一次」未实现，探针无任何重试分支 | [P-241 DESIGN §3](../arc-stage10-semantic-integrity/DESIGN.md)；`run_probe` 单次执行 |
| H-5 | Minor | `min_samples=64` 未在 Stage 10 调用点接线；P-241 v1.1 为表格类实验将其改为可配置 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py) `run_probe` 默认值；Stage 10 两处调用点 |
| H-6 | Minor | `_call_method` 的 `history` 第三参分支零测试覆盖 | `tests/test_integration_probe.py` 监视器均为 2 参 |
| H-7 | Minor | `import_modules` 失败路径（D-9 硬失败）无测试 | 同上，无坏模块 fixture |
| H-8 | Minor | monitor 构造的任意 `TypeError/AttributeError` 都被贴固定 `must accept (config), not (window)` 文案 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py) 构造异常分支 |
| H-9 | Minor | `_ProbeConfig` 对 `__slots__` Config 的 `vars()` 无守卫，子进程崩溃后失真为 `probe_error/unparseable` | 同上 `_ProbeConfig.__init__` |

## 2. 根因归类

- H-3/H-5：契约边界未闭环——前者缺重试，后者缺配置入口。
- H-6/H-7：行为已实现但无回归用例，属「声明未重数」。
- H-8/H-9：错误归因失真——把内部异常当成构造契约错误，把 slotted config 当成探针不可解析。

## 3. 范围

本批修复全部六项：H-3、H-5、H-6、H-7、H-8、H-9。H-1/H-2/H-4 已由 P-243 修复，不在范围。

## 4. 关键事实

1. 探针失败步骤枚举与 `ProbeResult` 字段已固定；H-3 的重试在 `run_probe` 外层完成，不改 `PROBE_SCRIPT` 判定。
2. NaN/Inf 失败可通过错误文本识别（`non-finite`、`nan`、`inf`），结构失败（缺入口、导入、超时）不含这些词。
3. `ExperimentConfig` 是冻结 dataclass，新增字段带默认值不会破坏既有 YAML；解析器可用 `_safe_int` 钳制下限。
4. `inspect.signature(cls)` 能区分「需要 keyword-only/第二个必填参」与「`(config)` 构造内部报错」。

## 5. 非目标

- 不改探针判定语义、白名单、monitor 发现规则。
- 不实现 R-2/R-3；不评价指标质量。
- 不重跑 B 站。

## 6. 验收（本批）

| ID | 判据 |
|---|---|
| A-1 | 非有限失败（dataset_shape/train/monitor）重试一次；第二次结果为准，`raw.retry_of` 记录首次失败 |
| A-2 | 结构失败（data_entry/import_modules/timeout/probe_error）不重试 |
| A-3 | `experiment.probe_min_samples` 默认 64、可配置、下限 1，并传入两处 `run_probe` |
| A-4 | `history` 第三参分支有测试并通过 |
| A-5 | 坏模块 → `failed_step="import_modules"` 且候选为坏模块 |
| A-6 | `(config)` 构造内部异常保留原错误文本；仅非 config 构造给 `(window)` 提示 |
| A-7 | `__slots__` Config 不再让探针崩溃 |
