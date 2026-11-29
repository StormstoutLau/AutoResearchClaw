---
id: arc-stage10-large-file-generation-DESIGN
type: design
version: 1.0
status: verified
date: 2026-11-29
depends: [arc-stage10-large-file-generation-RESEARCH]
upstream: arc-stage10-large-file-generation-RESEARCH
---

# 设计：单文件超出输出预算时的生成与修复（P-235）

> 本批为立项批：只出方案与验收口径，不改代码。

## 1. 决策

| ID | 决策 | 依据 |
|---|---|---|
| C-1 | **大文件判定**：单文件声明符号 ≥3 或体量 >12 KB（或预计 >8 000 token 输出）→ 进入分段路径；其余保持整文件（aider 的「拆小单元」优先于加预算） | 外部 T1 + L-5 |
| C-2 | **骨架先行**：先生成该文件骨架——模块 docstring、imports、每个顶层 class/def 的签名与 `pass`；`ast.parse` 通过后才进入填充 | ProjectGen / ChainCoder |
| C-3 | **按顶层定义分段填充**：每段一次请求，边界落在 class/def 之间，段首带模块头（docstring + imports）以便独立解析；回填后 `ast.parse` + 声明符号覆盖校验 | forge-full-output / IBM splitter |
| C-4 | **截断续写优先于重发**：`finish_reason=length` 时把已生成前缀作为 assistant 前缀，要求「从断点继续输出剩余部分」，最多 2 次；仍不完整才转 C-2 分段 | Anthropic prefill / Kimi partial / aider 自动分段 |
| C-5 | **大文件修复禁止整文件重写**：对 C-1 命中的文件，修复请求只针对缺失的符号，按「新增顶层定义」输出并插入到骨架位置，而不是回整个文件 | 本批 L-1/L-4 |
| C-6 | **遥测**：trace 增 `target_bytes`、`segments_total`、`segment_index`、`continuations`、`coverage`（声明符号命中率） | 需要区分「预算不足」与「模型不听话」 |

## 2. 被拒绝的替代方案

| 方案 | 拒绝理由 | 代价 |
|---|---|---|
| 直接把 `max_tokens` 提到 65 536 / 131 072 | 运行 O/R 已证 32 768 仍被 reasoning 吃掉；部分端点不支持且有成本 | 高成本、不可控 |
| 把 monitors.py 拆成多个文件 | 会改蓝图文件集合与符号归属，属契约变更（应单独立项） | 追溯链断裂 |
| 让模型输出 diff 补丁 | 需精确 pre-image，失败面是另一类高发错误（P-231 已拒） | 新增解析器 |
| 只加强 `catastrophic_rewrite` 门槛 | 只能拒收，不能产出正确文件；运行 S 的 7 次失败都在「产出」侧 | 仍无收敛路径 |

## 3. 数据流

```
_generate_large_module(name, spec, skeleton_needed)
  ├─ 请求骨架（imports + 签名 + pass） → ast.parse 校验
  ├─ for segment in skeleton.segments:
  │     请求该段实现（段首带模块头） → ast.parse 该段
  ├─ splice：按骨架顺序拼接，保留模块头
  ├─ verify：ast.parse + missing_symbols == [] + (name == main.py → entrypoint_issues == [])
  └─ 失败 → 逐段重试一次；仍失败 → 保留旧版并记 trace

_repair_missing_symbols(name, symbols)
  ├─ 若 C-1 命中：只请求缺失定义的源码片段，插入到对应位置
  └─ 否则：现有整文件路径（P-231/P-234）
```

## 4. 验收

1. fixture「单文件 5 类、预计超 32 768」→ 走骨架+分段，最终 `ast.parse` 通过、5 个符号齐全，调用数 ≤ 1 + 段数；
2. fixture「首段 length 截断」→ 续写一次后拼接完整（无重复、无缺失），trace `continuations=1`；
3. fixture「某段回填缺一个类」→ 拒收并保留旧版，trace 记 `segment_missing`；
4. fixture「P-234 场景（坏 data.py + 好 main.py）」行为不变；
5. 现有 138 项定向与全量回归不新增失败。

## 5. 非目标

- 不改变蓝图 schema 或文件集合（拆文件留待独立批次）；
- 不替换整文件格式在中小文件上的使用；
- 不引入 diff / SEARCH-REPLACE 解析器；
- 本批不部署、不重跑。
