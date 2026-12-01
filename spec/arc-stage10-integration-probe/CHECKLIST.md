---
id: arc-stage10-integration-probe-CHECKLIST
type: design
version: 1.0
status: accepted
date: 2026-12-01
depends: [arc-stage10-integration-probe-IMPLEMENTATION]
upstream: arc-stage10-integration-probe-IMPLEMENTATION
---

# 检查表：Stage 10 运行时集成门（P-242）

## 1. 行为核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-1 | 健康项目 | probe ok，monitor 分数 `std>0` | ✅ |
| C-2 | 数据集缺失 | `get_dataset` 返回 None → `dataset_none` | ✅ |
| C-3 | 训练失败 | 异常归到 `train` 步骤 | ✅ |
| C-4 | monitor 构造 | `(window)` → `must accept (config), not (window)` | ✅ |
| C-5 | 抽象基类 | 只发现叶子类，无 `NotImplementedError` | ✅ |
| C-6 | Mapping 透传 | 自定义键 `custom_key` 与 `vol_proxy` 仍在 | ✅ |
| C-7 | 无 monitor | `skipped`，不判失败 | ✅ |
| C-8 | 不写项目 | 项目目录文件快照前后一致 | ✅ |
| C-9 | 时间预算 | 总耗时 ≤180s | ✅ 0.034s（fixture） |
| C-10 | 报告 | `integration_probe.json` 原子写，成功/失败都有 | ✅ |
| C-11 | 超时 | `failed_step=timeout`，不抛异常 | ✅ |
| C-12 | 签名判定 | 使用 `inspect.signature`，不靠捕获 `TypeError` | ✅ |
| C-19 | 类式数据管线 | 无白名单入口 → `data_entry` 且 `files` 含 `data.py`，进入一轮修复 | ✅ |
| C-20 | B 站真实产物 | P-240 坏产物 → `dataset_none`；A-3 修复后 → `ok=true`（5 monitor）；v3 类式产物 → `data_entry` + `data.py` 候选 | ✅ |
| C-21 | 训练入口缺失 | 无 `train_model/fit_model/train` → `train` 且 `files` 含 `models.py` 候选，进入一轮修复；B 站 v3 补 wrapper 后复现 | ✅ |

## 2. 接入核验

| ID | 检查项 | 判据 | 结果 |
|---|---|---|---|
| C-13 | 位置 | smoke 之后、入口契约/证据门之前 | ✅ |
| C-14 | 失败即失败 | 探针失败返回 `StageStatus.FAILED` | ✅ |
| C-15 | 一轮修复 | 仅一个命中文件、一次 `code_repair`、一次重探针 | ✅ |
| C-16 | artifacts | 成功/失败均含 `integration_probe.json` | ✅ |
| C-17 | 入口未改 | 未改 `main.py` 绕过探针 | ✅ |
| C-18 | 边界登记 | S-064（`run_probe` subprocess） | ✅ |

## 3. 回归

| 项 | 结果 |
|---|---|
| 新增用例 | 13 passed |
| 受影响回归 | 110 passed |
| 边界守卫 | 17 passed |

## 4. 门禁

| 门禁 | 结果 |
|---|---|
| dc_validator | 0 违规（四文档） |
| step-gate | 5/5 |
| verify-anchor | 10 真实 / 0 硬性 / 0 软性 |
| backflow-audit | 0 待回写 |
| step_enforce | 通过（batch，digest_bound=1） |
| console_gen | 一致 |
| repo_stats | 一致（代码 386 文件 / 112099 行；测试 221 / 61848；P 批次 238） |
| pre-commit | 10/10 |

## 5. 异构复审（2026-12-01，v1.1）

复审方式：PR #63（base `p241-stage10-semantic-integrity`，5 commits）实施完成后换模型独立复审；两个复核子代理并行交叉验证 9 项发现（全部确认存在、0 误报）。**用户裁决：全部落档、保留完整证据链以支持取证重放，本轮不修代码**。

| ID | 级别 | 问题（证据锚点） | 取证重放 | 处置 |
|---|---|---|---|---|
| H-1 | Major | `train` 修复提示误导：`failed_step="train"` 同时覆盖「无训练入口」与「已有 `train_model` 运行期异常（如 matmul）」两条路径，但修复提示无条件追加 "No module-level training entry matched"（[researchclaw/pipeline/stage_impls/_code_generation.py#L3109](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3109)；双语义证据 = 探针 `run()` 缺失早退与异常捕获均返回 `train`） | `pytest tests/test_integration_probe.py::test_train_raising_fails -q` 复现异常路径；修复判据 = 仅当 `_probe.error` 含 `no white-listed training entry` 才追加该文案 | 落档，顺延后续批次 |
| H-2 | Major | 探针修复绕过 B-28 截断重试：`_chat_with_prompt` 无 `max_tokens`（[researchclaw/pipeline/stage_impls/_code_generation.py#L3129](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3129)），同文件 `_request_repair_response`（#L232）已实现截断升级 32768 但未在此使用；20KB+ `monitors.py` 整文件修复截断即判死（C-6 场景） | 对比同一修复回路其他调用点对 `_request_repair_response` 的使用 | 落档，顺延后续批次 |
| H-3 | Major | P-241 已裁决「训练出现 NaN → 同 seed 重试一次」（[spec/arc-stage10-semantic-integrity/DESIGN.md §3](../arc-stage10-semantic-integrity/DESIGN.md)）未实现，P-242 文档亦无显式 descope 记录；探针 `run()` 无任何重试分支 | 构造 score 返回 NaN 的 monitor fixture → `run_probe` → 立即 `failed_step=monitor:<Class>`，无第二次执行 | 落档，顺延后续批次（实现重试或显式记录 descope，二选一） |
| H-4 | Major | 裸围栏回退：`_extract_named_block(...) or _extract_code_block(...)` 在回复无目标文件名块时取**任意**首个围栏块写进目标文件（[researchclaw/pipeline/stage_impls/_code_generation.py#L3132](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3132)）；兜底 = 证据门从盘复检符号契约（[researchclaw/pipeline/codegen_evidence.py#L673](../../researchclaw/pipeline/codegen_evidence.py#L673)），但仅覆盖蓝图声明符号的文件 | 读 `_helpers.py` 两个提取函数语义 + `evaluate_stage10_evidence(delivered_dir=exp_dir)` 调用链 | 落档，顺延后续批次（修复 = 目标提取失败即放弃本轮修复） |
| H-5 | Minor | `min_samples=64` 未在 Stage 10 调用点接线（[researchclaw/pipeline/stage_impls/_code_generation.py#L3075](../../researchclaw/pipeline/stage_impls/_code_generation.py#L3075)）；P-241 v1.1 专为表格类实验将其改为可配置（RESEARCH §8） | `git grep -n "run_probe(exp_dir" researchclaw/pipeline` 查看调用点未传参 | 落档，顺延后续批次 |
| H-6 | Minor | `_call_method` history 第三参分支（`count>=3`）零测试覆盖（[researchclaw/pipeline/integration_probe.py#L304](../../researchclaw/pipeline/integration_probe.py#L304)） | tests 中 MONITORS_PY 监视器均为 2 参签名，`history` 恒被丢弃 | 落档，顺延后续批次 |
| H-7 | Minor | `import_modules` 失败路径（D-9 硬失败）无测试 | tests 无语法坏模块用例 | 落档，顺延后续批次 |
| H-8 | Minor | `cls(config)` 的任何 `TypeError/AttributeError` 均被贴上固定 `must accept (config), not (window)` 文案，即使异常源于 `__init__` 内部其他原因（[researchclaw/pipeline/integration_probe.py#L487](../../researchclaw/pipeline/integration_probe.py#L487)） | 构造 `__init__(self, config)` 内部因 config 缺属性抛 TypeError 的 monitor → 文案失真 | 落档，顺延后续批次 |
| H-9 | Minor | `_ProbeConfig` 对 `__slots__` 风格 Config 的 `vars()` 无守卫（[researchclaw/pipeline/integration_probe.py#L143](../../researchclaw/pipeline/integration_probe.py#L143)）→ 子进程无 JSON → 失真为 `probe_error/unparseable` | 构造 slotted Config fixture 重跑探针 | 落档，顺延后续批次 |

消解项（复核确认非问题，不计入发现）：探针修复导致的符号丢失由证据门从盘复检兜底；`_probe_ctx` 含 `main.py` 仅为 prompt 上下文，提取目标恒非 `main.py`；`train` 白名单泛匹配属 D-5 既定契约；v3 产物 monitor 分数常数属 R-3 边界内的如实报告。
