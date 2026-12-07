---
id: arc-stage10-blueprint-segmentation-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-07
depends: [arc-stage10-blueprint-segmentation-DESIGN]
upstream: arc-stage10-blueprint-segmentation-DESIGN
---

# 实施：P-315 改动清单

## 1. 代码

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/code_agent.py` | 新增 `_BLUEPRINT_SKELETON_SUFFIX`、`_BLUEPRINT_DETAIL_SUFFIX`、`BLUEPRINT_DETAIL_BATCH=2`；新增 `_segmented_blueprint`、`_blueprint_contract_call`、`_blueprint_detail_prompt`、`_merge_blueprint_details`；`_phase1_blueprint` 在 ladder 升级且精简重试被拒/原蓝图不可解析时调用分段生成 |
| `tests/test_p315_blueprint_segmentation.py`（新增） | 8 例：骨架+细节合并、批次数量、细节不可解析降级、骨架截断、单文件骨架无效、phase1 触发、compact 成功不分段、分段失败保留原蓝图 |
| `spec/arc-stage10-blueprint-segmentation/` | 本批四文档 |

无新增依赖：解析继续使用 PyYAML 与 `_parse_blueprint`。

## 2. 行为

1. happy path（蓝图一次成型）：调用次数与输出与 P-314 完全一致。
2. ladder 升级 + compact 被拒：先要骨架（≤4000 字符），再按每 2 个文件要契约（≤6000 字符）。
3. 合并后 `_is_valid_blueprint` 通过才采用；否则记 `blueprint_segmentation=failed` 并保留原路径。
4. 单个细节批失败只丢该批契约，骨架与顺序不受影响。

## 3. 验证

- 定向 `tests/test_p315_blueprint_segmentation.py`：8 passed。
- 蓝图相关回归（含 P-314、ladder、truncation、persistence、yaml repair、canonical、size budget）：95 passed。
- 全量 `pytest tests -q`：见 CHECKLIST。
- 门禁：见 CHECKLIST。

## 4. 边界

- 不接 provider structured outputs；不做流式 JSON。
- 不改变 `_compact_blueprint_retry`（P-314）与模块拆分（P-238）。
