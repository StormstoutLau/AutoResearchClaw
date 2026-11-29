---
id: arc-stage10-blueprint-size-budget-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-11-30
depends: [arc-stage10-skeleton-generation]
upstream: arc-master-roadmap
---

# 调研：蓝图层单文件规模预算（P-238）

> **档位**：S1 计划落地型。P-237 DESIGN D-4 已给出结论与阈值，本批不再做外部检索，只把该结论变成可执行的规划检查。
>
> **来源定位**：P-237 的顺延项。P-237 明确「不实现生成侧改动」，把 D-4（蓝图层拆模块）留给后续批次。

## 1. 问题

P-237 的 A/B 表明瓶颈不在生成协议，而在**单文件规模**：同一契约下整文件一次调用即通过，骨架需要 19–38 次调用且协议有效运行 0/2。因此 D-4 要求把规模问题前移到蓝图层——生成前按预计行数/输出 token 做预算，超限先拆模块，再逐文件生成。

当前没有这条链路：

- 蓝图 prompt 只有「≤5 个 py 文件」「每类 ≥20 行」等下限，没有单文件上限，也没有 `max_lines` 字段。
- `_module_line_budget` 能读 `max_lines`，但只把结果写进 prompt 的 BUDGET 提示，不阻断、不拆分（P-210 D-6 的有意选择）。
- 蓝图解析失败时已有一次「YAML-only 修复」模式可复用，但超限文件不会触发任何重规划。

本批要回答的是：**在什么信号下、用什么方式拆、失败如何回退**，同时保持 P-210「只提示不硬门」的语义不变。

## 2. 本地事实

| # | 事实 | 锚点 |
|---|---|---|
| L-1 | 蓝图 prompt 规定「≤5 个 py 文件」「每类 ≥20 行」，无单文件上限，格式示例无 `max_lines` | [shared.py#L928-L946](../../researchclaw/prompts/shared.py#L928-L946) |
| L-2 | `_module_line_budget` 优先蓝图 `max_lines`，否则 `file_max_lines=300`，下限 40 | [code_agent.py#L1247-L1255](../../researchclaw/pipeline/code_agent.py#L1247-L1255) |
| L-3 | 该预算只拼进 prompt 的 BUDGET 提示，不阻断生成（P-210 D-6 的既定语义） | [code_agent.py#L1380-L1392](../../researchclaw/pipeline/code_agent.py#L1380-L1392) |
| L-4 | 蓝图解析失败已有一次 `yaml_repair`：附解析错误 + 引号规则，成功即替换并落盘 | [code_agent.py#L712-L779](../../researchclaw/pipeline/code_agent.py#L712-L779) |
| L-5 | 修复侧已按 400 行分流整文件/块编辑（P-236 D-1），生成侧采用同一常量可避免两套口径 | [spec/arc-stage10-edit-protocol-repair/DESIGN.md](../arc-stage10-edit-protocol-repair/DESIGN.md) |
| L-6 | 蓝图只要可解析且 ≥2 文件带 `generation_order` 即可进入顺序生成，不需要额外 schema | [code_agent.py#L1227-L1239](../../researchclaw/pipeline/code_agent.py#L1227-L1239) |

## 3. 依据

| # | 依据 | 用途 |
|---|---|---|
| E-1 | P-237 D-4：单文件 >400 行或 >12k tokens 视为拆分信号，拆成多个模块后再逐文件生成 | 阈值与动作 |
| E-2 | P-237 D-5：只有在「32768 + 续写」后仍截断 ≥2 次、或单文件稳定 >12k tokens 时才重开骨架 | 本批不得引入第二套生成协议 |
| E-3 | P-237 AB_BASELINE：真实模型把 400 行契约压到约 2k 输出 token；骨架 0/2 | 拆分是成本更低的预防手段 |
| E-4 | P-210 D-6：行预算只提示不硬门，硬门会误杀合法长文件 | 拆分失败必须保留原蓝图 |
| E-5 | P-236 D-1：≥400 行或跨 ≥2 单元走块编辑，<400 行走整文件 | 常量与分层口径一致 |

## 4. 结论

1. **规划期按估算行数触发一次拆分修复**，阈值 400 行；估算优先用蓝图的 `max_lines`，缺失时按「20 + 12×顶层单元数 + 伪代码行数」折算。
2. **token 面在生成后用实际字符长度判**（`len(code)/4 > 12k`）。规划期无法区分长行，强行折算只会得到与行数完全共线的假信号。
3. **拆分只做一次，且是 best-effort**：解析失败、结构不合法、或拆完仍超限，一律保留原蓝图继续生成，绝不阻断（E-4）。
4. **遥测落 `blueprint_size.json`**：每文件估算、计划超限、拆分结果、拆后仍超限、生成后实际超限，供 E-2 的重开判据取证。
5. **prompt 同步声明预算与拆分规则**，并把总文件数上限从 5 放宽到 8，否则规则自相矛盾。

## 5. 来源

- [spec/arc-stage10-skeleton-generation/DESIGN.md](../arc-stage10-skeleton-generation/DESIGN.md) D-4/D-5
- [spec/arc-stage10-skeleton-generation/AB_BASELINE.md](../arc-stage10-skeleton-generation/AB_BASELINE.md)
- [spec/arc-stage10-generation-budget-contract/DESIGN.md](../arc-stage10-generation-budget-contract/DESIGN.md) D-6
- [spec/arc-stage10-edit-protocol-repair/DESIGN.md](../arc-stage10-edit-protocol-repair/DESIGN.md) D-1
- 仓内代码：[code_agent.py](../../researchclaw/pipeline/code_agent.py)、[shared.py](../../researchclaw/prompts/shared.py)
