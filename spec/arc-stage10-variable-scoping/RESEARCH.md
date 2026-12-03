---
id: arc-stage10-variable-scoping-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-04
depends: [arc-stage10-signature-contract-IMPLEMENTATION]
upstream: arc-stage10-signature-contract-IMPLEMENTATION
---

# 调研：变量作用域检查误报导致 b20 修复循环

## 1. 背景

b20（P-279 部署后）Stage 10 在 01:39 生成 7 个模块后，hard validation 连续两轮
报 46 / 41 条 `UnboundLocalError` 风险：

```text
[data.py:122] Variable 'alpha' is assigned only inside an if-branch but used at line 124
[data.py:162] Variable 'transition_window' is assigned only inside an if-branch but used at line 164
[models.py:197] Variable 'h' is assigned only inside an if-branch but used at line 207
```

整文件修复只接受了 `methods.py` / `training.py`，`data.py` 修复后语法错误，
`evaluate.py` / `models.py` 未返回；b20 因此卡在 Stage 10，未进入 Stage 11/12。

## 2. 现状证据

| 事实 | 证据 |
|---|---|
| 规则只按“赋值行 < 使用行”判定，未判断使用是否在同一 if 分支内 | [validator.py](../../researchclaw/experiment/validator.py#L736-L783) |
| `_collect_if_only_assignments` 只收集 if 分支，不收集 else/elif 的另一条路径 | [validator.py](../../researchclaw/experiment/validator.py#L786-L811) |
| 同一函数内任意更晚的 `Load` 都会触发，包括同一 if 体内和嵌套函数 | 同上 |
| CodeAgent 把含 `UnboundLocalError` 的告警当 critical | [code_agent.py](../../researchclaw/pipeline/code_agent.py#L2197-L2206) |
| `auto_fix_unbound_locals` 复用同一套朴素判断，可能给假阳性插入 `var = None` | [validator.py](../../researchclaw/experiment/validator.py#L814-L901) |

## 3. 误报模式（b20 真实代码）

1. 在 `if` 体内赋值并在同一 `if` 体内使用：
   `if post.size: alpha=...; mix=...; out[cp:] = ...`
2. `if/else` 两个分支都赋值，之后使用：
   `if abrupt: transition_window=1 else: transition_window=...; if transition_window <= 1: ...`
3. 只在 `else` 分支赋值并在该 `else` 内使用：
   `else: end=...; ramp[cp:end]=...; ramp[end:]=1.0`
4. 变量在函数体其他非 if 结构（for/with）中已赋值，仍被当成 if-only。

## 4. 缺口

- 缺少“分支作用域”概念：使用点是否位于赋值所在的分支内。
- 缺少“全路径赋值”判断：if/else 都赋值时，if 之后应视为已定义。
- 缺少嵌套 if 的独立范围：外层分支范围不能掩盖内层 if 可能未赋值。
- 误报会触发高成本 LLM 修复，并把正确代码改坏。

## 5. 登记范围

| 批次 | 主题 | 优先级 |
|---|---|---|
| P-280 | Stage 10 变量作用域误报修复 | P1 |

## 6. 非目标

- 不做完整的数据流/控制流分析；只修复 if 分支范围、if/else 全路径和 else 路径。
- 不改变真实 `UnboundLocalError` 仍为 critical 的语义。
- 不修改 Stage 10 的修复轮次、预算或 probe 顺序。
