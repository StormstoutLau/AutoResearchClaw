---
id: arc-entrypoint-metric-contract-RESEARCH
type: design
version: 1.0
status: verified
date: 2026-12-08
depends: []
upstream: null
---

# 调研：入口 METRIC_DEF 名称写盘前校验（P-328）

## 1. 问题（p327 生产证据）

| ID | 问题 | 证据 |
|---|---|---|
| Q-1 | 入口契约只检查 `METRIC_DEF` 是否出现，不检查其名称 | `entrypoint_contract.py` L98 仅做 `"METRIC_DEF" not in code` |
| Q-2 | 名称不一致只在 evidence gate 暴露，且 evidence 失败不修复 | p327 `codegen_evidence.json`：`metric_mismatch`，`blueprint metric 'primary_metric' != METRIC_DEF 'condition'`；`_code_generation.py` L4693 直接返回 FAILED |
| Q-3 | 入口生成已经拿到蓝图 metric，但模型输出未被告知名称不合规 | `metric = resolve_metric(stage_dir, metric)` 后传入 `_ensure_entrypoint`；p327 main.py 打印 `METRIC_DEF: condition monitor seed ...` |
| Q-4 | 失败发生在 3853s 后，前面 probe/entrypoint/smoke 全部通过 | p327 `stage_verdict.json`：probe、entrypoint、smoke 均 pass，仅 evidence fail |

## 2. 调研方法

### 2.1 使用的工具

| 工具 | 用途 |
|------|------|
| p327 `codegen_evidence.json` / `stage_verdict.json` | 确认唯一失败门禁与耗时 |
| p327 `experiment/main.py` L149 | 确认 `METRIC_DEF` 实际输出内容 |
| 本仓 `entrypoint_metric_name` / `normalize_metric` | 复用 evidence gate 的同一套解析 |
| 本仓 `_ensure_entrypoint` / `_new_contract_issues` | 确认写盘前校验与 P-326 回灌路径 |

### 2.2 调研范围

- **时间范围**: 2026-12-08（p327 Stage 10 运行结果）
- **领域**: 入口契约、METRIC_DEF 名称一致性、证据门禁
- **排除**: 蓝图 metric 占位符来源、evidence gate 的失败分类

### 2.5 标准工具复用检查（立项前置）

| 问题域 | 候选标准工具 | 接入成本 | 许可 / 离线约束 | 判定 |
|--------|-------------|---------|----------------|------|
| 名称解析与比较 | `entrypoint_metric_name` + `normalize_metric` | 零 | 已有单测 | 直接复用 |
| 写盘前拒绝 | `_new_contract_issues` + P-326 回灌 | 零 | 已有单测 | 直接复用 |
| 入口重生成 | `_generate_entrypoint` / `_ensure_entrypoint` | 零 | 已有单测 | 直接复用 |
| 事后修复 evidence | evidence gate 修复路径 | 高 | 按设计不修复 | 不采用 |
| 新写 metric 解析器 | 无 | 中 | 与 evidence gate 重复 | 不采用 |

- **自研理由**：仅在已获取蓝图 metric 的入口路径上补一次同一语义比较。
- **未采用事后修复的证据**：p327 evidence 失败后直接 `exit_class=hard_contract`，无修复轮。

## 3. 调研发现

1. `entrypoint_metric_name` 已能排除注释与 docstring 干扰，是从 `print` 实参提取名称的权威实现。
2. `normalize_metric` 已处理大小写、空格与连字符差异，可直接用于一致性比较。
3. `_entrypoint_issues` 被 `_new_contract_issues` 复用，扩展它能同时覆盖首次写盘与“仅拦截新增问题”的语义。
4. P-326 已把 `_new_contract_issues` 的输出回灌到一次重试，因此写盘前发现即可自愈。
5. metric 为空时应保持原行为，避免影响未解析出 metric 的路径。

## 4. 综合分析

| 方案 | 评价 |
|---|---|
| 不做改动 | 名称错误持续到 evidence gate，整段耗时后硬失败 |
| 在 evidence gate 加修复 | 与 B-32 M2“evidence 失败不修复”的既有设计冲突 |
| 写盘前比较 METRIC_DEF（本批） | 复用解析与回灌，失败可在一次生成内修正 |
| 只改提示词强调名称 | 无强制校验，仍可能输出错误名称 |

## 5. 验收（调研层）

| ID | 判据 |
|---|---|
| R-1 | p327 失败点与耗时证据可定位 |
| R-2 | §2.5 覆盖解析、写盘拦截、重生成与 evidence 路径 |
| R-3 | 明确复用 `entrypoint_metric_name` / `normalize_metric` |
| R-4 | 明确空 metric 保持原行为 |
