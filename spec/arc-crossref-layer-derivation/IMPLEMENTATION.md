---
id: arc-crossref-layer-derivation-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-15
depends: [arc-crossref-layer-derivation-DESIGN]
upstream: arc-crossref-layer-derivation-DESIGN
---

# 实施：layer 按被索引对象定级

> **Spec 步骤**：T1。

## 1. 改动清单

| # | 文件 | 位置 | 改动 |
|---|---|---|---|
| 1 | `researchclaw/agents/research_tools.py` | L35-50 | 新增 `_CROSSREF_T1_TYPES`（4 项）与 `_OPENALEX_T2_TYPES`（5 项）常量，含注释说明按对象定级 |
| 2 | 同上 | L58-77 | 新增 `_layer_from_object_type(object_type, t1_types, t2_types, default_layer="T1")`：缺失 type → `default_layer`（零回归）；allow-list 或 deny-list 二选一 |
| 3 | 同上 | L145-154 | `search_openalex` 改用 deny-list 推导，结果项新增 `"type"` |
| 4 | 同上 | L167-182 | `lookup_crossref` 改用 allow-list 推导（`default_layer="T2"`），结果项新增 `"type"` |
| 5 | 同上 | L247-252 | `claims_from_tool_calls` docstring 增 R-3 约束（`verified` = 存在性，非内容核验） |
| 6 | 同上 | L264-275 | source 聚合新增 `"type": item.get("type", "")` 透传 |
| 7 | `tests/test_p313_research_tools.py` | L122-199 | 新增 7 个函数（参数化后 **18 例**）：Crossref 四型 T1、三型 T2、缺失保 T2；OpenAlex 三型 T2、primary/missing 保 T1；type 透传 + evidence 校验 |

未改动：`search_arxiv`、`fetch_url`、`evidence_from_code_search`、`research_evidence.py`、`stage10_*`。

## 2. 关键实现

```python
def _layer_from_object_type(object_type, t1_types, t2_types,
                            default_layer="T1"):
    ctype = str(object_type or "").strip().lower()
    if not ctype:
        return default_layer, ""
    if t2_types is not None:
        return ("T2" if ctype in t2_types else "T1"), ctype
    return ("T1" if ctype in t1_types else "T2"), ctype
```

两个调用方：

```python
# lookup_crossref（allow-list）
layer, object_type = _layer_from_object_type(
    message.get("type"), _CROSSREF_T1_TYPES, None, default_layer="T2",
)

# search_openalex（deny-list）
layer, object_type = _layer_from_object_type(
    work.get("type"), frozenset(), _OPENALEX_T2_TYPES,
)
```

## 3. 测试读数

| 套件 | 结果 |
|---|---|
| `tests/test_p313_research_tools.py` | **29 passed**（原 11 + 新 18），0.45 s |
| `tests/test_p312_research_evidence.py` + `test_p313` + `test_p330_stage10_preflight.py` | **51 passed**，0.52 s |

全仓引用面已核：`grep "research_tools|claims_from_tool_calls|lookup_crossref"` 在 `tests/` 下**仅命中 `test_p313_research_tools.py`**，无其他套件受影响。

## 4. 与裁决的对应

| 裁决 | 落地 |
|---|---|
| R1-1（Crossref 按 `message.type` 推导；四型 T1、其他 T2） | 改动 1 / 2 / 4 |
| R1-2（三源统一「按对象定级」；工具只影响 content_verified） | 改动 3 / 4（OpenAlex 同步）；arXiv 不变（本身只索引预印本） |
| R1-3（先于 M-2、独立成批、改运行时不得并入 T3） | 本批为 T1 独立批；M-2 尚未实施 |
| R-3（`verified` 名不副实，须改名或加文档约束） | 改动 5（加 docstring 约束；改名属 Q-3′ S1，另批） |

## 5. 回退

纯增量：删除两个常量与 `_layer_from_object_type`，把两处调用改回字面量 `"T1"` / `"T2"`，并移除 `"type"` 字段与 7 个新测试函数即可完全回到修复前行为。无数据迁移、无配置项、无新增依赖。
