---
id: arc-stage10-repair-scope-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-repair-scope-RESEARCH]
upstream: arc-stage10-repair-scope-RESEARCH
---

# 设计：修复作用域与提示来源（P-316）

## 1. 文件名提取

| ID | 规则 |
|---|---|
| S-1 | 统一正则 `\[([^\]\s:]+\.py)(?::\d+)?\]`，同时接受 `[main.py]` 与 `[data.py:48]` |
| S-2 | `_critical_files` 为唯一入口；`_repair_critical_issues` 不再自带一份正则 |
| S-3 | 只返回 issue 中点名的文件；未点名的 issue 不参与文件名集合 |

## 2. 作用域上限

| ID | 规则 |
|---|---|
| A-1 | 有点名文件且存在于项目 → 只修这些文件 |
| A-2 | 无点名文件，或点名文件都不存在 → 项目级兜底，但最多 `MAX_UNSCOPED_REPAIR_FILES=3` 个（按文件名排序） |
| A-3 | 触发上限时记录 `Unscoped critical issue — repairing 3/7 file(s)` |

## 3. 蓝图来源

| ID | 规则 |
|---|---|
| B-1 | 修复提示优先使用 `stage-10/architecture_spec.yaml`（canonical） |
| B-2 | 无 canonical 时才解析原始 `arch_spec` |
| B-3 | `_parse_blueprint` 只在 sanitized 与 raw 两次都失败时记录错误；单次失败不再打印 |

## 4. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-316-1 | 修正则而不是再加兜底 | P-304 的「全量兜底」正是 28 分钟/轮的来源 |
| D-316-2 | 项目级兜底保留但上限 3 | 真有项目级问题时仍能修复，代价可控 |
| D-316-3 | 修复提示读 canonical 蓝图 | 磁盘版本已解析、体积更小，避免重复解析原始 YAML |
| D-316-4 | parse 错误只在全部失败时记录 | 单次 sanitize 失败不代表蓝图不可用，旧日志误导诊断 |
| D-316-5 | 本轮不改 `_conditional_scoping_risks` 的嵌套检测 | 需单独评估误报与修复面，留作后续批次 |

## 5. 边界

- 不改变硬校验的 CRITICAL 判定与阻断语义。
- 不改变 `_repair_by_edits` / 整文件回退的协议。
- 不新增依赖；pylint 仍是检测源，调度策略自研。

## 6. 验收

见 [CHECKLIST](./CHECKLIST.md)。
