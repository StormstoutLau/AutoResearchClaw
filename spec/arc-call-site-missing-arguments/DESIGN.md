---
id: arc-call-site-missing-arguments-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-call-site-missing-arguments-RESEARCH]
upstream: arc-call-site-missing-arguments-RESEARCH
---

# 设计：调用点缺少必填参数检测（P-327）

## 1. 判定规则（C-1）

| ID | 规则 |
|---|---|
| C-1-1 | 必填位置参数数量 = `posonlyargs + args` 总数减去 `defaults` 数量 |
| C-1-2 | 已提供参数名 = 调用中前 N 个位置实参对应的形参名，加上所有显式关键字名 |
| C-1-3 | 若任一必填位置参数名不在已提供集合中，报告一条缺参问题 |
| C-1-4 | 关键字实参可以满足对应的位置参数，混合调用（位置 + 关键字）不误报 |

## 2. 跳过条件（C-2）

| ID | 规则 |
|---|---|
| C-2-1 | 调用含 `*args` 时跳过（无法静态确定实参数量） |
| C-2-2 | 调用含 `**kwargs` 时跳过（无法静态确定关键字集合） |
| C-2-3 | 定义含 `*args`（`vararg`）时保持既有跳过行为 |

## 3. 报告与集成（C-3）

| ID | 规则 |
|---|---|
| C-3-1 | 问题格式：`[file] fn() is missing required argument(s) a, b; 'source.py' defines (a, b, c)` |
| C-3-2 | 参数过多与未知 kwarg 的既有判定、顺序与消息不变 |
| C-3-3 | `_new_contract_issues` 继续通过 `call_site_issues` 收集该问题并加 `[call_site]` 前缀 |
| C-3-4 | P-326 的入口拒绝原因回灌自动生效，不新增重试路径或门禁 |

## 4. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-327-1 | 扩展 `call_site_issues` 而非新增检查器 | 调用点解析与变参跳过逻辑已经存在 |
| D-327-2 | 只检测必填位置参数，不检测必填 keyword-only | 与本批 p323 证据对齐，避免扩大误报面 |
| D-327-3 | 保持静态问题非阻断 | 不改变既有门禁分级 |
| D-327-4 | 继续跳过变参调用/定义 | 静态无法确定实参集合，误报成本高于收益 |

## 5. 边界

- 不修改蓝图签名检查与 `signature_mismatches`。
- 不修改 probe、静态门禁与修复预算。
- 不改变 `_new_contract_issues` 的“只拦截新增问题”策略。

## 6. 验收

见 [CHECKLIST](./CHECKLIST.md)。
