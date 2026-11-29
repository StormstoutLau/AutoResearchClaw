---
id: arc-stage10-blueprint-size-budget-DESIGN
type: design
version: 1.0
status: verified
date: 2026-11-30
depends: [arc-stage10-blueprint-size-budget-RESEARCH]
upstream: arc-stage10-blueprint-size-budget-RESEARCH
---

# 设计：蓝图层单文件规模预算（P-238）

> **基于调研**: [RESEARCH.md](./RESEARCH.md) v1.0
> **范围**：落地 P-237 D-4。只做规划期拆分与遥测，不改生成协议、不实现骨架。

## 1. 决策

| ID | 决策 | 被拒替代 | 理由 |
|---|---|---|---|
| D-1 | 规划估算：蓝图的 `max_lines` 优先；缺失时按 `20 + 12 × 顶层单元数 + 伪代码行数` 折算，单元含类/函数/方法/声明符号 | ① 只认 `max_lines`；② 用 tokenizer 精确计数 | ① 旧蓝图没有该字段，只认它会漏判；② 规划期没有真实代码可数，且成本高 |
| D-2 | 计划触发阈值 = 估算行数 **>400**；token 面（>12k）在生成后按实际字符长度判（`len(code)/4`） | 规划期用行数×10 折算 token | 折算值与行数完全共线，等于重复同一信号；真实 token 只在代码写出后才能测 |
| D-3 | 超限触发**一次**拆分修复，沿用 `yaml_repair` 的模式：原 prompt + 超限文件清单 + 拆分规则，`max_tokens=32768` | ① 多次拆分重试；② 直接让阶段失败 | ① 一次不成就说明模型不遵从，重试只会放大成本；② 违反 P-210 D-6 的软门语义 |
| D-4 | 拆分结果必须同时满足：可解析、`_is_valid_blueprint`、拆后无超限文件；否则**保留原蓝图**继续生成 | 采用「部分变好」的拆分结果 | 拆完仍超限的蓝图与原来等价，却可能丢掉未超限文件的细节 |
| D-5 | 遥测落 `blueprint_size.json`：每文件估算、`oversize_planned`、`blueprint_size_split`、`oversize_after_split`、`oversize_actual` | 只写日志 | D-5（P-237）的重开判据需要跨运行可读的证据，日志会被轮转 |
| D-6 | prompt 声明「单文件 ≤400 行且 ≤12k 输出 token，超出必须拆模块」，格式增加 `max_lines`，总文件上限 5→8 | 只加代码检查、不改 prompt | 模型看不到规则时，拆分修复只能被动纠错；5 个文件的上限会让拆分无法落地 |
| D-7 | 若模型给出 `max_lines` 非法值，按 D-1 的估算回落，不报错 | 校验失败即拒绝蓝图 | 与 `_module_line_budget` 的既有回落一致 |

## 2. 接口

```python
# researchclaw/pipeline/code_agent.py
BLUEPRINT_MAX_FILE_LINES = 400
BLUEPRINT_MAX_OUTPUT_TOKENS = 12_000

_estimate_module_lines(file_spec) -> int
_blueprint_size_signals(blueprint) -> list[{"file": str, "est_lines": int}]
CodeAgent._split_oversized_blueprint(system, user, *,
                                     signals, inputs_digest, prompt_version)
CodeAgent._record_actual_module_size(file_name, code) -> None
CodeAgent._write_blueprint_size(blueprint) -> None
```

流程：

```text
blueprint parsed
  └─ 每文件估算行数（D-1）
       ├─ 全部 ≤400 ──> 原蓝图进入顺序生成
       └─ 存在 >400 ──> 一次拆分修复（D-3）
              ├─ 解析 + 结构 + 无超限 ──> 用拆分版（落盘 canonical）
              └─ 任一失败 ──> 原蓝图（D-4）
  └─ 写 blueprint_size.json（D-5）
生成每个模块后
  └─ 实际 >400 行或 >12k tokens ──> oversize_actual，重写遥测
```

## 3. 验收

| ID | 验收 | 证据 |
|---|---|---|
| A1 | 估算优先 `max_lines`，非法值按单元/伪代码回落 | `test_declared_max_lines_wins` / `test_invalid_max_lines_falls_back_to_promise` |
| A2 | 类方法计入单元数，跨过 400 行 | `test_nested_methods_are_counted` |
| A3 | 超限蓝图被拆分并落盘；步骤账本出现 `size_split` | `test_oversized_blueprint_is_split_and_persisted` |
| A4 | 拆分不可解析 / 拆后仍超限均保留原蓝图，不抛错 | `test_unparsable_split_keeps_the_original` / `test_still_oversized_split_keeps_the_original` |
| A5 | 未超限时零额外调用 | `test_blueprint_within_budget_costs_no_extra_call` |
| A6 | 生成后实际行数/字符长度超限被记录 | `test_over_line_budget_is_recorded` / `test_over_token_budget_is_recorded` / `test_sequential_generation_updates_the_artifact` |
| A7 | prompt 含预算与 `max_lines` | `test_prompt_states_the_per_file_budget` |

## 4. 非目标

- 不实现 P-237 的骨架 / 逐单元填充（重开判据未满足）。
- 不改 8192→32768 生成预算链、续写与模块失败语义。
- 不改修复侧 400 行分流（P-236 D-1）。
- 不把规模预算变成硬门：拆分失败照常生成。
- 不新增配置项；阈值是常量，需要时再按现场数据调整。
