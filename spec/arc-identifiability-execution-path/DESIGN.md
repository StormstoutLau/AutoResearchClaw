---
id: arc-identifiability-execution-path-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-16
depends: [arc-identifiability-execution-path-RESEARCH]
upstream: arc-identifiability-execution-path-RESEARCH
---

# 设计：用真实 `_execute_code_generation` 验证 U-3 的执行面

> **Spec 步骤**：T1。只新增一个测试文件；生产代码零改动。

## 1. 范围

| 单元 | 内容 |
|---|---|
| E-1 夹具 | 合成健康项目（config/data/models/monitors/main 五文件）+ 预置蓝图 + 桩 LLM |
| E-2 三态断言 | 声明一致 ⇒ pass；声明被违反 ⇒ FAILED + unidentifiable；无声明 ⇒ warn |
| E-3 顺序与落盘 | `identifiability` 在 gate_report 里位于 `evidence` 与 `grant` 之间；违反时无 `grant` 记录；`identifiability_report.json` 三态正确 |

## 2. 决策

### D-1 不跑真实 LLM 的 C 站 run

| 方案 | 成本 | 取舍 |
|---|---|---|
| C 站真实 Stage 10 | 约 62 分钟 / 约 4800 万 tokens / 29 attempts；需部署 main 到 `~/arc-p348-src`（非 git 树，且有 B-41 偏离） | 否：成本与风险都不成比例 |
| **真实函数 + 桩 LLM + 合成项目** | 4 例约 17 s，无网络 | **采用** |
| 只保留源码级守卫（P-367 现状） | 0 | 否：不执行，无法发现「门被提前 return 跳过」这类接线故障 |

门的输入是蓝图与交付文件；LLM 只是这些输入的产出方，不是门判据的一部分。所以用桩 LLM 提供确定的
健康项目，即可覆盖「执行面」。

### D-2 走 legacy 单发路径

`experiment.code_agent.enabled=False` + 一个固定响应的桩 LLM：Stage 10 走 legacy 单发
（`_extract_multi_file_blocks`），不依赖 CodeAgent 的多阶段编排，也不需要网络。对照：p346/p343 真实
run 走的是 CodeAgent，但两条路径在 evidence gate 之后汇合到同一段代码（本门所在位置），所以对
「门本身的执行面」而言等价。

### D-3 用 `hyperparameters.hidden_dim` 造漂移

通过蓝图的 `identifiability.hyperparameters` 声明 `hidden_dim`，让真实代码里 `Config.hidden_dim = 16`
与之比对：一致时 pass，设计写成 99 时触发 `identifiability_hyperparam_drift`。这条码正是 P-372
在真实产物上命中的同一条，避免造一个只有测试懂的假码。

### D-4 不断言 `StageResult.decision`

`StageResult.decision` 默认值是 `"proceed"`，现有 FAILED 返回未改它；本批不动生产代码，因此不做
断言，避免把历史行为写成新契约。

## 3. 不做

- 不新增/修改生产代码（门接线、判定器、gate 注册都不动）。
- 不做 C 站真实 LLM 现场 run（留观察项）。
- 不改 P-367 的源码级守卫（继续保留）。

## 4. 回退

删除 `tests/test_p373_identifiability_execution_path.py` 即完全回退；无生产代码、无配置、无落盘格式变更。
