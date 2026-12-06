---
id: arc-stage10-internal-consistency-repair-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: [arc-stage10-internal-consistency-repair-RESEARCH]
upstream: arc-stage10-internal-consistency-repair-RESEARCH
---

# 设计：确定性修复前置、入口不变量与调用点契约（P-303）

## 1. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-303-1 | CodeAgent 硬校验发现 CRITICAL 后，先对相关文件调用 `auto_fix_unbound_locals`，修复结果必须可 parse，然后立即复检；只有复检仍失败才进入 LLM 修复 | 修复器已存在；PyTy 证明静态分析驱动 + 机械验证有效；Huang 证明无外部反馈的 LLM 自修会退化 |
| D-303-2 | Review 合并时保护入口：若旧 `main.py` 合法而新文件违反 `entrypoint_issues`，保留旧文件并记录拒绝 | Agentless 的补丁验证阶段；p301 的 21:10 事故正是合并绕过门禁 |
| D-303-3 | 新增 `call_site_issues`：解析本地模块导入与调用，只报确定性 `TypeError`（位置参数过多、未知关键字），跳过 `*args`/`**kwargs` | 现有 `signature_mismatches` 只查声明 vs 实现；CrossCodeEval 证明跨文件上下文缺失是系统性失败 |
| D-303-4 | 调用点问题接入两处：CodeAgent 硬校验（CRITICAL）与晚写门禁 `_new_contract_issues`（仅拒绝新引入的问题） | 与 P-297/P-299 的「只拦回归」策略一致，避免继承问题阻塞修复 |

## 2. 判定规则

- D-303-1：仅处理 CRITICAL 行中点名的 `.py` 文件；`fixed == code` 或 `count == 0` 不消耗修复轮；结果必须通过 `ast.parse` + `compile`。
- D-303-2：只在「旧文件合法、新文件非法」时拒绝；两者都非法时保持原行为，不掩盖已有问题。
- D-303-3：定义含 `*args` 时跳过位置参数检查；调用含 `*` 或 `**` 解包时跳过；关键字检查仅在定义无 `**kwargs` 时启用。
- D-303-4：晚写门禁用「修复前集合」做差集，只有新出现的调用点问题才拒绝写入。

## 3. 非目标

- 不实现 M2（编辑格式按模型能力分级）与 M5（修复元规则），列为后续批次。
- 不引入 pylint / pyright / mypy 运行时依赖。
- 不改变探针判定、探针修复预算与生成顺序。
- 不检查第三方库调用点（只针对本批次交付的本地模块）。

## 4. 验收

见 [CHECKLIST](./CHECKLIST.md)。
