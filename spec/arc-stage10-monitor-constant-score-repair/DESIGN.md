---
id: arc-stage10-monitor-constant-score-repair-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-06
depends: [arc-stage10-monitor-constant-score-repair-RESEARCH]
upstream: arc-stage10-monitor-constant-score-repair-RESEARCH
---

# 设计：Stage 10 monitor 常数分数修复（P-298）

## 1. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-298-1 | `repair_issues` 对 `monitor:*` + `is constant` 追加索引修复指令：窗口切片必须用绝对时间下标 `t`，不能用 enumerate 的 `i`；仅预热步填 0，之后分数必须变化 | 本次真实根因是索引混淆，通用“返回非常数”提示不足以定位 |
| D-298-2 | `PROBE_REPAIR_ROUNDS` 2 → 3，仍为有界预算 | 连续两次成功修复后才暴露第三个失败目标（data.py → methods_adjoint.py → methods_base.py），2 轮不足 |

## 2. 判定规则

- D-298-1 仅在 `failed_step` 以 `monitor:` 开头且错误含 `is constant` 时触发；`returned an empty array` 保留 P-261 原文。
- D-298-2 只改常量；`_next_probe_repair_round` 的判定逻辑与目标重算不变。

## 3. 接入点

1. `integration_probe.repair_issues`：新增常数分数分支。
2. `_code_generation`：修复预算常量与注释。

## 4. 非目标

- 不改变探针脚本逐 monitor 失败即停的结构（一次性收集全部 monitor 失败需要改 `ProbeResult` 形状，本批不做；预算 3 覆盖本次串行深度）。
- 不自动改写 monitor 代码。
- 不改 v1/v2 分层判定。

## 5. 验收

见 [CHECKLIST](./CHECKLIST.md)。
