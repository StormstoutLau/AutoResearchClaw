---
id: arc-stage10-skeleton-generation-DESIGN
type: design
version: 1.0
status: verified
date: 2026-11-30
depends: [arc-stage10-skeleton-generation-RESEARCH]
upstream: arc-stage10-skeleton-generation-RESEARCH
---

# 设计：首次生成大文件——A/B 基线后的取舍（P-237）

> **基于调研**: [RESEARCH.md](./RESEARCH.md) v1.0
> **范围**：本批把 RESEARCH §4 要求的 A/B 基线做完，并据此决定「文件级骨架 + 逐函数填充」是否进入生成路径。**不实现生成侧改动**。
> **证据**：[AB_BASELINE.md](./AB_BASELINE.md)（方法、三臂读数、失败模式、局限）与 [ab-baseline.json](./ab-baseline.json)（机器可读报告）。

## 1. 决策

| ID | 决策 | 依据 |
|---|---|---|
| D-1 | **不采用文件级骨架 + 逐函数填充**（既不设默认，也不设条件分支）。在 ~400 行 / ~2k 输出 token 的契约上，整文件 1 次调用即通过；骨架需 19–38 次调用、输入 token 约 40 倍、协议有效运行 0/2 通过 | AB_BASELINE §4/§5；离线与真实读数 |
| D-2 | **整文件 + 续写仍是首选大文件路径**：首轮预算内截断即追加续写（≤3 次），沿用 P-235 C-4 的拼接与空指令处理 | 真实 `whole_cont` 3/3 通过；离线 42k 字符 3 次调用、2 次截断后通过 |
| D-3 | **32768 提预算保留为第二级**，不新增第三级自动回退；32768 后仍截断即按模块失败上报，不静默续写 | 真实 `whole32` 2/3 通过；离线 2 次调用、1 次截断后通过；B-34 M1-b 已在位 |
| D-4 | **把规模问题前移到蓝图层**：生成前按单文件预计行数/输出 token 做预算，`>400 行` 或 `>12k tokens` 视为拆分信号，拆成多个模块后再逐文件生成 | RESEARCH §4「备选路线」；本批证据显示瓶颈是单文件规模而非生成协议 |
| D-5 | **重开判据（唯一）**：出现可复现证据——真实文件在「32768 + 续写」后仍截断 ≥2 次，或单文件输出稳定 `>12k tokens`——才重开骨架设计与实施；否则不做 | 避免把未复现的社区假设变成主路径（RESEARCH §4） |
| D-6 | **若未来重开，协议硬约束**：填充 prompt 必须携带完整契约；body 反缩进需容错首行；禁止返回签名、`pass`、`NotImplementedError`；逐单元 `ast.parse` + 签名 hash + 拼装后冒烟 | 本批 `skeleton` 臂现场失败模式（返回签名、`pass`、错缩进、骨架自身损坏） |
| D-7 | **遥测口径固定**：`calls`、`prompt/completion tokens`、`truncations`、`wall_s`、`ast_ok`、`contract_ok`、`signature_drift`、`smoke_ok`；报告落 `ab-baseline.json` | 需要区分「预算不足」「模型不遵从」「模型缺陷」三类失败 |

范围：D-1..D-7。不改 `code_agent._generate_code`、不改蓝图 schema、不改修复侧、不实现骨架。

## 2. 被拒绝的替代方案

| 方案 | 拒绝理由 |
|---|---|
| 直接实现骨架并设为默认 | RESEARCH 无文件级量化证据；本批 A/B 显示同规模下整文件调用数低 19–38 倍且通过率更高 |
| 骨架替换续写 | 续写是唯一有公开读数（aider 55.1%→64.0%）且真实 3/3 通过的手段；骨架 0/2 |
| 按字节阈值（8/12 KB）分层 | 字节与截断无稳定关系；同一字节数下 token 密度差异大，RESEARCH 已改口径为行数/token |
| 类级填充 | 单个类仍可能数百行，不能保证单次输出不截断 |
| 仅靠 32768、不保留续写 | 真实 600+ 行文件在 32768 下仍可能截断；续写成本更低且已有实现 |

## 3. 数据流

```
blueprint
  └─ 文件规模预算（D-4）
       ├─ 单文件 ≤400 行且预计 ≤12k tokens ──> 整文件生成（首轮预算）
       │        └─ finish_reason=length ──> 续写（≤3 次，D-2）
       │                 └─ 仍 length ──> 32768 提预算（D-3）
       │                          └─ 仍 length ──> 该模块失败上报
       └─ 单文件 >400 行或 >12k tokens ──> 拆分为多模块后回到上一分支
```

骨架分支（`skeleton` → 逐单元填充 → AST 拼装）**不进入**生产路径。

## 4. 验收

| ID | 验收 | 证据 |
|---|---|---|
| A1 | harness 可离线复现三臂，判定链（语法/契约/签名漂移/冒烟）齐全 | `--offline` 三臂均通过；AB_BASELINE §3 |
| A2 | 离线 42k 字符合成模块：整文件截断后可由续写与 32768 修复 | `whole_cont` 3 calls/2 truncations、`whole32` 2 calls/1 truncation，均通过 |
| A3 | 真实模型三臂读数落盘，含失败模式 | `ab-baseline.json`；`whole_cont` 1.0、`whole32` 0.0（模型格式化缺陷）、`skeleton` 0.0 |
| A4 | 结论可追溯到证据与局限（单模型、单 rep、未进入 >12k token 区间） | AB_BASELINE §5/§6 |
| A5 | 本批零生成侧代码改动 | `git diff` 仅 `tools/ab_p237/` 与 spec 文档 |

> 说明：A3 的 `whole32` 真实读数在一次运行中因模型自身 `format_table` 缺陷失败，不是截断导致；三次独立运行中 `whole32` 为 2/3，`whole_cont` 为 3/3（AB_BASELINE §4.2）。

## 5. 非目标

- 不实现骨架生成、`interface.lock`、逐单元拼装（D-1/D-5 重开前不做）。
- 不改 `_generate_code`、蓝图 schema、编辑/修复协议。
- 不部署 B 站、不重跑 Stage 10（本批为离线与端点级实验）。
- 不新增蓝图层拆分的实现（D-4 是口径，落地另开批次）。
