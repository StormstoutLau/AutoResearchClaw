---
id: arc-stage10-blueprint-segmentation-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-blueprint-segmentation-RESEARCH]
upstream: arc-stage10-blueprint-segmentation-RESEARCH
---

# 设计：蓝图分段生成（P-315）

## 1. 触发条件

| ID | 规则 |
|---|---|
| T-1 | 只在 `_chat_with_ladder` 发生升级（`_budget != _start`，即出现截断）时考虑分段 |
| T-2 | 原蓝图可解析但 P-314 精简重试被拒绝 → 进入分段 |
| T-3 | 原蓝图不可解析（截断导致） → 直接进入分段 |
| T-4 | 正常一次成型的蓝图不增加任何调用（happy path 零变化） |

## 2. 两阶段调用

| ID | 规则 |
|---|---|
| S-1 | **骨架调用**：同 system prompt，追加 `_BLUEPRINT_SKELETON_SUFFIX`；只要求 `name/generation_order/dependencies/purpose(≤80)/max_lines`，总长 < 4000 字符，`max_tokens=min(budget, 8192)` |
| S-2 | **细节调用**：按 `BLUEPRINT_DETAIL_BATCH=2` 分批，追加 `_BLUEPRINT_DETAIL_SUFFIX`；只要求本批文件的 `classes/functions/required_symbols`，总长 < 6000 字符，`max_tokens=8192` |
| S-3 | 两次调用均用 `_parse_blueprint` 解析；截断、异常或不可解析一律返回 `None`，不重试 |

## 3. 合并规则

| ID | 规则 |
|---|---|
| M-1 | 以文件 basename 匹配；骨架中没有的文件名直接忽略 |
| M-2 | 细节只写入 `classes/functions/required_symbols/symbols`，且必须是非空 list |
| M-3 | `generation_order/dependencies/purpose/max_lines` 永远由骨架持有，细节中的同名字段被丢弃 |
| M-4 | 单个细节批失败只丢失该批契约，骨架仍可用；骨架失败才整体失败 |

## 4. 采用与降级

| ID | 规则 |
|---|---|
| A-1 | 合并后必须通过 `_is_valid_blueprint`（≥2 个带 `generation_order` 的文件）才采用 |
| A-2 | 采用时序列化为 canonical YAML，更新 `arch_spec`，写 `_codegen_diag["blueprint_segmentation"]="applied"` |
| A-3 | 骨架失败记 `failed`，保留原蓝图（可能为 `None`），继续走既有 `_repair_blueprint_yaml` |
| A-4 | 诊断只记录 `applied/failed`，不记录模型原文 |

## 5. 决策

| ID | 决策 | 理由 |
|---|---|---|
| D-315-1 | 不做 provider 级 structured outputs | 本地端点能力不确定，且 schema 约束不解决体积 |
| D-315-2 | 骨架与细节分离，细节每批 2 个文件 | 单批回答足够小，调用次数可控（8 文件 = 5 次） |
| D-315-3 | 顺序与依赖只由骨架决定 | 细节调用可能重复输出 order，若允许覆盖会打乱生成顺序 |
| D-315-4 | 细节失败局部降级 | 契约缺失已有 `missing_symbols` 与 P-314 symbol-only 恢复兜底 |
| D-315-5 | 复用 PyYAML 与 `_parse_blueprint` | 不新增依赖，沿用既有 sanitize 逻辑 |

## 6. 边界

- 不改变模块级生成、拆分（P-238）、探针与证据链。
- 不做流式 JSON、不做多轮工具化规划。

## 7. 验收

见 [CHECKLIST](./CHECKLIST.md)。
