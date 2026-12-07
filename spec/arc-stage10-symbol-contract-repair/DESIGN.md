---
id: arc-stage10-symbol-contract-repair-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-symbol-contract-repair-RESEARCH]
upstream: arc-stage10-symbol-contract-repair-RESEARCH
---

# 设计：定义级契约修复（P-318）

## 1. 修复范围

| ID | 规则 |
|---|---|
| S-1 | 待修名 = `missing` ∪ 违规文本中 `^(\w+) signature ` 提取的名字，去重保序 |
| S-2 | 无待修名（只剩 call-site 违规）时不调用模型，直接返回空串 |
| S-3 | 提示词只要求输出这些名字的顶层定义；已存在但签名错误的，要求完整重发该定义 |

## 2. 合并

| ID | 规则 |
|---|---|
| M-1 | 对 base 与 snippet 分别建立顶层定义映射：函数/类名、`Assign` 目标名、`AnnAssign` 目标名 |
| M-2 | 函数/类的起始行包含装饰器；结束行取 `end_lineno` |
| M-3 | 名字在 snippet 与 base 都存在 → 用 snippet 文本原位替换 base 行范围 |
| M-4 | 只在 snippet 存在 → 追加到模块末尾 |
| M-5 | snippet 缺少任一待修名 → 返回空串（拒绝半修复） |
| M-6 | 合并结果必须 `compile` 通过；替换按行号倒序执行 |

## 3. 诊断与失败语义

| ID | 规则 |
|---|---|
| F-1 | 合并失败保持 P-314 的失败路径（记录 `module_failures` 并抛 `ModuleExtractionError`） |
| F-2 | 成功时记 `symbol_only_repairs` 并输出 `contract satisfied after symbol-only repair` |
| F-3 | 模型调用异常、片段为空、base 无法解析 → 返回空串，不抛出 |

## 4. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-318-1 | 在 code_agent 内实现轻量 AST 合并，不跨层引用 stage 的 `_symbol_slice_repair` | 避免分层倒置，逻辑仅约 40 行 |
| D-318-2 | 支持函数、类、常量赋值四类顶层定义 | 覆盖 p317 的常量+签名混合场景 |
| D-318-3 | 缺失任一请求名即拒绝 | 半修复会让下一次校验继续失败，浪费预算 |
| D-318-4 | 仍只做一轮 | 片段小、可编译校验；多轮留给后续观察 |

## 5. 边界

- 不修复其他文件的 call-site arity；这类违规仍按原路径失败。
- 不改变 `file_contract_violations` 的判定。
- 不改变整文件定向修复与蓝图生成。

## 6. 验收

见 [CHECKLIST](./CHECKLIST.md)。
