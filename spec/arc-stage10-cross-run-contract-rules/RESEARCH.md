---
id: arc-stage10-cross-run-contract-rules-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: []
upstream: null
---

# 调研：Stage 10 跨轮契约规则与构造签名提示（P-301）

## 1. 现象

- p298（4419s）：`monitor:HiddenStateTauKLMonitor: TypeError: '>' not supported between instances of 'SmallLNN' and 'int'`；`monitors.py:114` 的 `int(max(2, window))` 收到的是模型对象——探针按 `(config, model, dataset)` 位置传参，monitor 的 `__init__` 却是 `(window, detect_z)`。
- 修复提示只有 AssertionError/TypeError 原文，没有构造契约说明。
- p297：入口生成两次被拒（缺 `_registry`/语法错误），最终 `dedicated entrypoint generation failed`。
- 跨轮经验失效：p298 的 `evolution/lessons.jsonl` 不含 p297 的条目（新 run 从 baseline 复制）；`code_agent.py` 完全没有 evolution/lessons 引用。

## 2. 现有机制

| ID | 事实 | 证据 |
|---|---|---|
| F-1 | 经验叠加层只在 legacy 单发路径注入 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2398-L2407) |
| F-2 | `code_agent.py` 无任何 evolution/lessons 引用；`EvolutionStore` 只读当前 run 目录 | `code_agent.py` 全文 / [evolution.py](../../researchclaw/evolution.py#L387-L429) |
| F-3 | `repair_issues` 无 monitor 构造签名分支 | [integration_probe.py](../../researchclaw/pipeline/integration_probe.py#L195-L363) |
| F-4 | 入口生成提示只给符号契约块，没有骨架 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L794-L801) |
| F-5 | 入口失败后回退 `synthesize_entrypoint`，但其它模块没有入口函数时仍直接失败 | [\_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L815-L829) |

## 3. 缺口

| ID | 缺口 | 影响 |
|---|---|---|
| G-1 | 生成前没有任何契约规则，历史失败模式反复重演 | 同一类契约漂移在多轮重复出现 |
| G-2 | monitor 构造签名不匹配没有可操作提示 | 修复轮方向不明 |
| G-3 | 入口生成缺少确定性骨架 | 反复缺 `__main__`/METRIC_DEF/声明符号 |

## 4. 验收（调研层）

| ID | 判据 |
|---|---|
| A-1 | p298 traceback 与 lessons 文件对比可核验 |
| A-2 | 三个缺口分别映射到提示构造、经验注入与入口提示 |
| A-3 | 与 P-297/P-299/P-300（晚写与修复轮）边界清晰 |
