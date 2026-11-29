---
id: arc-stage10-scoped-contract-gate-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-11-29
depends: [arc-stage10-repair-minimal-edit, arc-stage10-split-rejection-accounting]
upstream: arc-master-roadmap
---

# 调研：晚写入校验的作用域（P-234）

> **档位**：S1 缺陷型（§2.3）。根因由运行 R attempt 1 的日志直接给出。

## 1. 问题

运行 R attempt 1（01:36:24 → 06:58:00，5 h 21 min）里，**每一个**修复都被无关文件拖死：

```
06:27:44 entrypoint candidate rejected before write
         (data.py: syntax error (expected '(', line 25);
          symbol contract: declared symbols not found ... data.py 9 个)
         — keeping the previous main.py
06:39:16 symbol contract still broken after one repair: data.py 9 个
         → 丢弃整组（含已修好的 main.py）
06:46:59 entrypoint candidate rejected before write（仍因 data.py）
06:57:57 regen attempt 2 rejected → restoring previous files
```

main.py 的候选本身通过入口契约（5 477 / 7 823 字符，含 guard 与 `METRIC_DEF`），却因为**先前就存在**的 data.py 缺陷被拒。结果 5 小时 21 分钟里没有任何修复落地。

运行 R attempt 3 最终 DONE（36769.3 s，`codegen_evidence.json` 为 `ok=true / failures=[]`），说明链路本身可走通；浪费集中在 attempt 1/2 的**判定作用域**。

## 2. 本地事实

| # | 事实 | 锚点 |
|---|---|---|
| L-1 | `_ensure_entrypoint` 写盘前用 `_contract_issues(candidate, blueprint)` 校验**整个文件集** | [\_code_generation.py#L454](../../researchclaw/pipeline/stage_impls/_code_generation.py#L454) |
| L-2 | `_ensure_symbol_contract` 以全局 `remaining` 判定，任何文件仍缺符号即返回原文件、丢弃全部修复 | [\_code_generation.py#L710](../../researchclaw/pipeline/stage_impls/_code_generation.py#L710) |
| L-3 | 对齐重生成也用全局 `_contract_issues` 判定，继承缺陷会触发整组回滚 | [\_code_generation.py#L2547](../../researchclaw/pipeline/stage_impls/_code_generation.py#L2547) |
| L-4 | 继承缺陷来自 CodeAgent 交付的 data.py（语法错 + 9 个声明符号缺失），后续路径无法一次补齐 | 运行 R `p233-stage10.log` |
| L-5 | 全球判定让「修好一个文件」永远不可见，日志只显示拒绝 | 同上 |

## 2.3 档位与最小来源

- **档位**：S1。
- **来源**：E1 ≥2 —— 运行 R 日志四段拒绝记录、`repair_trace.jsonl` 的 `symbol_contract still_missing` 三次、代码读码。
- **豁免**：判定作用域缺陷，本机可用「坏 data.py + 好 main.py」夹具复现。

## 2.4 降级链

MCP 学术检索（S1 豁免，未调用）→ 运行 R 日志 → repair_trace → 仓内代码。

## 3. 结论

晚写入校验必须只拦**本次改动新引入**的问题；符号修复按文件接受，已修好的文件立即写盘，余量交出口证据门。判定应「防回归」，不应「要求全绿」。

## 4. 来源

- 运行 R：B 站 `~/arc-runs/g7-baseline/p233-stage10.log`（06:19–06:58）、`stage-10/repair_trace.jsonl`
- [\_code_generation.py#L454](../../researchclaw/pipeline/stage_impls/_code_generation.py#L454)
