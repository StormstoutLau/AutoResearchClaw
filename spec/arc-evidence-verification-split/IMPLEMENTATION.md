---
id: arc-evidence-verification-split-IMPLEMENTATION
type: design
version: 1.0
status: verified
date: 2026-12-15
depends: [arc-evidence-verification-split-DESIGN]
upstream: arc-evidence-verification-split-DESIGN
---

# 实施：两维核验字段与别名兼容

> **Spec 步骤**：T1。

## 1. 改动清单

| # | 文件 | 位置 | 改动 |
|---|---|---|---|
| 1 | `researchclaw/pipeline/research_evidence.py` | L1-19 | 模块 docstring 增 Q-3′ S1 段落：`verified` 被重载，现拆两维，`content_verified` 本模块不写 |
| 2 | 同上 | L30-36 | 新增 `_source_flag(source, *keys)`：任一键为真即真（别名兼容载体） |
| 3 | 同上 | L50-54 | `_validate_source` 存在性检查改 `_source_flag(source, "existence_verified", "verified")`；错误文案改为点名两字段 |
| 4 | 同上 | L124-142 | `evidence_from_code_search` 的 source 增 `existence_verified` / `content_verified: False`，保留 `verified` |
| 5 | `researchclaw/agents/research_tools.py` | L266-281 | `claims_from_tool_calls` 的 source 同上（元数据检索只确认存在） |
| 6 | `tests/test_p312_research_evidence.py` | L64-88 | 更新存在性错误断言；新增 3 例（显式 existence 通过 / 缺两字段报错 / content 缺失不阻塞） |
| 7 | `tests/test_p313_research_tools.py` | L205-213 | 新增 1 例：source 三字段的取值关系（existence=True / content=False / 别名=True） |

未改动：`validate_evidence` 的 T1 与独立来源规则、`evidence_from_code_search` 的 T3 定级、layer 推导（P-355）、`stage10_*`。

## 2. 关键实现

```python
def _source_flag(source: dict, *keys: str) -> bool:
    return any(bool(source.get(key)) for key in keys)


# _validate_source
if not _source_flag(source, "existence_verified", "verified"):
    issues.append(
        f"{label}: source not existence-verified "
        "(set existence_verified, or the legacy alias verified)"
    )
```

写入侧（两处同构）：

```python
"existence_verified": bool(item.get("ref")),
"content_verified": False,
"verified": bool(item.get("ref")),   # 别名，兼容既有消费者
```

## 3. 测试读数

| 套件 | 结果 |
|---|---|
| `tests/test_p312_research_evidence.py` + `tests/test_p313_research_tools.py` | **41 passed**，0.41 s |

## 4. 与裁决的对应

| 裁决 | 落地 |
|---|---|
| Q3S1（拆两维 + 别名为前者） | 改动 2 / 3 / 4 / 5 |
| Q3S2（门禁分层） | **本批不做**——`content_verified` 无写入方，设硬门会 strand 每个 run（见 DESIGN §4） |
| Q3S4（Stage 10 只补 content_verified，不重做存在性） | 改动 4 / 5：存在性仍由工具返回决定，仅新增内容维 |
| R-3（`verified` 名不副实） | 改动 1 / 3：语义写入 docstring，错误文案不再声称「已核验」 |

## 5. 回退

删除 `_source_flag`、把 `_validate_source` 恢复为读 `verified`、移除两处新增字段与 4 个新测试用例即可完全回退；历史 payload 与新 payload 在回退后仍可读（`verified` 一直保留）。无数据迁移、无配置项、无新增依赖。
