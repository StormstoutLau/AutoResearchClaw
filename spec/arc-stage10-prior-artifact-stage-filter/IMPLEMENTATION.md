---
id: arc-stage10-prior-artifact-stage-filter-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-03
depends: [arc-stage10-prior-artifact-stage-filter-DESIGN]
upstream: arc-stage10-prior-artifact-stage-filter-DESIGN
---

# 实施：Stage 12 读取归档实验目录（P-269）

## 1. 交付

| 文件 | 内容 |
|---|---|
| `researchclaw/pipeline/_helpers.py` | 新增 `_STAGE_DIR_RE` 与 `_canonical_stage_dirs`；`_read_prior_artifact`、`_find_prior_file` 改用规范候选集 |
| `tests/test_prior_artifact_stage_filter.py` | 8 例：归档排除、版本快照保留、目录/文件读取、新阶段优先、仅归档返回 None |

## 2. 实现要点

- **候选集收窄**：`stage-10.bak-*`、`stage-10.p242-*`、`stage-12.bak-*` 不再参与查询。
- **保留版本快照**：`stage-13_v1` 仍匹配，collider 增量与 R14-2 行为不变。
- **两个入口同源**：`_read_prior_artifact` 与 `_find_prior_file` 共用 `_canonical_stage_dirs`。
- **不回退归档**：只有归档目录时返回 `None`，让调用方显式失败，而不是静默用旧项目。

## 3. 测试

```text
python -m pytest tests/test_prior_artifact_stage_filter.py -q             → 8 passed
python -m pytest tests/test_fabrication_guards.py \
  tests/test_prior_artifact_stage_filter.py -q                            → 18 passed
python -m pytest tests/test_rc_executor.py -q                             → 212 passed
```

## 4. 边界

- 未改同阶段内的版本优先级。
- 未改其他模块的 `glob("stage-*")` 调用点。
- 未部署 B 站；合并后只需重跑 Stage 12（Stage 10 产物保留）。
