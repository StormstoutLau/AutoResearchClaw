---
id: arc-entrypoint-metric-contract-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: [arc-entrypoint-metric-contract-RESEARCH]
upstream: arc-entrypoint-metric-contract-RESEARCH
---

# 设计：入口 METRIC_DEF 名称写盘前校验（P-328）

## 1. 校验规则（C-1）

| ID | 规则 |
|---|---|
| C-1-1 | 新增 `_entrypoint_contract_issues(code, metric)`：基础入口问题 + METRIC_DEF 名称比较 |
| C-1-2 | 使用 `entrypoint_metric_name(code)` 提取名称，`normalize_metric` 做一致性比较 |
| C-1-3 | 名称不一致时报告 `METRIC_DEF names '<actual>' but the blueprint metric is '<metric>'` |
| C-1-4 | `metric` 为空时直接返回基础问题，不改变既有行为 |

## 2. 接入点（C-2）

| ID | 规则 |
|---|---|
| C-2-1 | `_generate_entrypoint` 的初始提示问题与候选验收均使用新 helper |
| C-2-2 | `_ensure_entrypoint` 的入口体检、磁盘候选采纳、注解/补丁验收使用新 helper |
| C-2-3 | `_new_contract_issues` 增加可选 `metric` 参数，before/after 都使用新 helper |
| C-2-4 | `_ensure_entrypoint` 内的 3 处调用与 regen 路径传入当前 metric |

## 3. 失败与回灌（C-3）

| ID | 规则 |
|---|---|
| C-3-1 | 名称不一致视为新增契约问题，候选不写盘 |
| C-3-2 | P-326 的一次定向重试自动携带该问题，模型可据此改为蓝图 metric |
| C-3-3 | 重试仍失败时保持既有确定性恢复，不写回不合格候选 |
| C-3-4 | evidence gate 保持不变，继续做最终一致性兜底 |

## 4. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-328-1 | 复用 evidence gate 的名称解析与归一化 | 避免两套解析产生分歧 |
| D-328-2 | 只拦截“新增”名称不一致 | 保持 P-234 的增量拦截语义 |
| D-328-3 | 不修改 evidence gate 的失败策略 | 本批只前移发现时间 |
| D-328-4 | 不修改蓝图 metric 的占位符来源 | 与本批契约一致性问题解耦 |

## 5. 边界

- 不改变 `entrypoint_issues` 的公开签名。
- 不改变 smoke/probe/静态门禁。
- 不处理 `Primary metric key: primary_metric` 的上游占位符问题。

## 6. 验收

见 [CHECKLIST](./CHECKLIST.md)。
