---
id: arc-stage10-internal-consistency-repair-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: []
upstream: null
---

# 调研：Stage 10 内部一致性失败与修复动作选择（P-303）

## 1. 现象（p300 / p301，2026-12-06）

| 现象 | 证据 |
|---|---|
| 硬校验 7 个 CRITICAL 全为 `UnboundLocalError`（变量仅在 if 分支赋值） | p301 日志 20:52；`methods_core` ×4、`methods_hierarchical` ×2、`methods_conditions` ×1 |
| 块编辑连续 `block_syntax: NEW block does not parse`，`methods_core` 两次后被停止 | p301 日志 20:53–20:54 |
| 自有模块签名漂移：`_inject_regime_shift` 调用 5 个位置参数，定义只接受 4 个 | p301 日志 20:05 |
| `main.py` 在 Review 后重写，丢失 `__main__` 守卫与 `METRIC_DEF` | p301 日志 21:10、21:56 |

## 2. 现有机制

| ID | 事实 | 证据 |
|---|---|---|
| F-1 | `UnboundLocalError` 有自研流敏感检测，且已判为 CRITICAL | [validator.py](../../researchclaw/experiment/validator.py#L1079-L1103)、[code_agent.py](../../researchclaw/pipeline/code_agent.py#L2254-L2263) |
| F-2 | 存在确定性修复 `auto_fix_unbound_locals`，但在 CodeAgent 之后才调用 | [validator.py](../../researchclaw/experiment/validator.py#L1122-L1135)、[_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2840-L2856) |
| F-3 | 符号契约只比对蓝图声明与实现，不检查调用点 | [codegen_evidence.py](../../researchclaw/pipeline/codegen_evidence.py#L813-L846) |
| F-4 | Review 修复直接 `files.update(fixed)`，没有入口契约保护 | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L3650-L3660) |
| F-5 | 晚写门禁覆盖语法、符号、入口、导入、数据入口，但不覆盖调用点 | [_code_generation.py](../../researchclaw/pipeline/stage_impls/_code_generation.py#L636-L690) |

## 3. 缺口

| ID | 缺口 | 后果 |
|---|---|---|
| G-1 | 确定性可修的问题被交给 LLM | 修复轮空转，且引入新缺陷 |
| G-2 | 调用点 arity 无人检查 | 运行期 `TypeError`，探针阶段才暴露 |
| G-3 | 入口不变量没有写后重放 | Review 一次重写即回退到无入口状态 |

## 4. 外部证据（S2）

| 来源 | 结论 | 类型 |
|---|---|---|
| Huang et al., ICLR 2024, arXiv:2310.01798 | 无外部反馈时自我纠错无效甚至变差 | T1 |
| Chow et al., ICSE 2024, DOI:10.1145/3597503.3639184（PyTy） | 静态分析驱动修复 85.4%，结果可机械验证 | T1 |
| Xia et al., arXiv:2407.01489（Agentless） | 定位→修复→验证三段式优于复杂 agent | T2 |
| Ding et al., NeurIPS 2023, arXiv:2310.11248 | 跨文件上下文缺失是系统性失败 | T1 |
| Aider 基准（aider.chat/docs/benchmarks.html） | 弱模型 whole file 46% vs diff 30% | T3 |
| SWE-agent, arXiv:2405.15793 | 编辑后 lint，失败不落盘并回灌 | T2 |
| pyright / pylint E0601 / ruff F821 官方文档 | E0601 与 `reportPossiblyUnboundVariable` 覆盖分支未赋值，F821 不覆盖 | T1 |

空白：没有文献直接研究「多阶段流水线入口守卫丢失」；最接近 Lost in the Middle（TACL 2024, arXiv:2307.03172），仅作外推。

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| A-1 | 四类现象均有 p301 日志或代码证据 |
| A-2 | 每个缺口对应至少一条 T1/T2 外部证据 |
| A-3 | 方案不引入新外部服务，不改变探针判定 |
