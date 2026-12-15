---
id: arc-evidence-verification-split-DESIGN
type: design
version: 1.0
status: verified
date: 2026-12-15
depends: [arc-evidence-verification-split-RESEARCH]
upstream: arc-evidence-verification-split-RESEARCH
---

# 设计：两维核验字段与别名兼容

> **Spec 步骤**：T1。依据 [RESEARCH](RESEARCH.md) §2 的「S1 不设硬门」边界。

## 1. 数据契约

source 对象新增两个字段，语义互不蕴含：

| 字段 | 含义 | 谁能置真 |
|---|---|---|
| `existence_verified` | 该 `ref` 确实由某个工具返回 | 工具聚合层（`claims_from_tool_calls` / `evidence_from_code_search`） |
| `content_verified` | 已回原文并确认内容支持该断言 | **仅**回原文核验（本批无实现，恒 `False`） |
| `verified` | **别名**，等价于 `existence_verified`；保留以兼容既有 payload 与消费者 | 同 `existence_verified` |

## 2. 读取侧：别名兼容

新增 `_source_flag(source, *keys)`（`research_evidence.py` L30-36），`_validate_source` 的存在性检查改为：

```python
if not _source_flag(source, "existence_verified", "verified"):
```

三种输入均被正确判定：

| 输入 | 结果 |
|---|---|
| 只有 `existence_verified: true` | 通过 |
| 只有 `verified: true`（历史 payload） | 通过 |
| 两者皆无 / 皆假 | 报 `source not existence-verified (set existence_verified, or the legacy alias verified)` |

## 3. 写入侧：两个构造点

| 构造点 | 改动 |
|---|---|
| `research_tools.claims_from_tool_calls`（L266-281） | 每条 source 同时写 `existence_verified` / `content_verified: False` / `verified`（别名） |
| `research_evidence.evidence_from_code_search`（L124-142） | 同上；代码搜索结果属 T3 且同样只确认标识符存在 |

## 4. 为什么不设硬门

`content_verified` 当前**没有任何写入方**。若在 S1 就要求「T1 方法学结论必须 ≥1 条 content_verified」，则所有 claim 立即不合规，而 `_code_generation.py` L3213-3216 对不合规 claim 是 **硬 `raise`** ⇒ 每条 run 都会在 Stage 10 失败。

这与 P-348 的处置同类（metric gap 若设硬门会 strand 每个 run，故降 WARN）。因此 S1 只落字段，S2 在**回原文核验的写入方就绪后**再加门禁。

## 5. 不变式

- I-1 语义分离：内容支持不得由存在性推导。
- I-2 向后兼容：历史 payload（仅 `verified`）继续通过校验。
- I-3 无隐式提升：本批不产生任何 `content_verified: true`。
- I-4 消息准确：校验错误文案点名两个字段，避免继续误导为「已核验」。

## 6. 风险

| 风险 | 说明 | 处置 |
|---|---|---|
| 消费者只读 `verified` | 当前 `verified` 仍写出，行为不变 | 无 |
| 未来有人把 `content_verified` 默认 True | 会使 S2 门禁失效 | I-3 写入 DESIGN 与 CHECKLIST，S2 批须加守卫测试 |
| payload 体积增长 | 每 source +2 布尔 | 可忽略（单 run 数十条） |

## 7. 非目标

不实现回原文核验、不改 `validate_evidence` 的 T1/独立来源规则、不改 layer、不升 payload 版本号。
