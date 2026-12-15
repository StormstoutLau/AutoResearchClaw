---
id: arc-retrieval-source-config-DESIGN
type: design
version: 1.1
status: verified
date: 2026-12-16
depends: [arc-retrieval-source-config-RESEARCH]
upstream: arc-retrieval-source-config-RESEARCH
---

# 设计：源可配置 + 墙钟预算 + 测试断网

> **Spec 步骤**：T1。两层互不替代：产品层治现场（运维能自救），测试层治 CI（不再受外部限流支配）。

## 1. 单元切分

| 单元 | 内容 | 依赖 | 可独立回退 |
|---|---|---|---|
| R-1 | `search_papers_multi_query` 增 `deadline_s`（循环开头判预算） | 无 | 删参数与判据 |
| R-2 | `check_novelty` 增 `sources` / `deadline_s` 并透传 | R-1 | 删参数与 `_search_budget` |
| R-3 | Stage 08 从 `config.literature_search` 取值 | R-2 | 删两行 `getattr` |
| R-4 | `LiteratureSearchConfig.search_deadline_s`（默认 20 s，0 = 不限） | 无 | 删字段与解析 |
| R-5 | `LiteratureSearchConfig.collect_deadline_s`（默认 0 = 不限）+ Stage 04 接线（P-371/F-6） | R-1 | 删字段与 `deadline_s=` 一行 |
| R-6 | `_search_budget` 以 `is not None` 区分「空序列 = 不检索」（P-371/F-7） | R-2 | 改回 `if sources` |
| T-1 | `tests/conftest.py` autouse fixture 在**源客户端层**断网 | 无 | 删 fixture |

## 2. R-1 预算语义

- 判据位置：`for` 循环**开头**，避免「查询发起后再检查」。
- `deadline_s` 为 `None` 或 `0` ⇒ 不设预算（向后兼容）。
- 耗尽时**返回已取结果**并 `logger.warning`，不抛异常——novelty 是 best-effort，
  截断比整段失败更可接受。
- 局限（显式声明）：预算只能拦住「后续查询」，**拦不住单个查询内部的 S2 重试链**
  （`_MAX_RETRIES × _TIMEOUT_SEC` 仍可能吃掉数十秒）。要彻底根治需把 deadline 下推到
  每个 HTTP 重试，属后续批；本批另有 R-2/R-3 让运维直接**关掉**那个源，效果更强。

## 3. R-2 透传口径

`_search_budget(sources, deadline_s)` 只在**显式给定**时放进 kwargs：
`None` 表示沿用检索模块自己的默认源与无预算。这样默认值仍只在一处定义
（`_DEFAULT_SOURCES`），不会出现「改了一处忘了另一处」的漂移。

**F-7（P-371）**：判据用 `sources is not None` 而非 `if sources`——空序列 `()`
是**显式要求不检索**，与 `None`（沿用默认源）语义不同，必须透传。配置层
`_parse_literature_search_config` 仍把空列表回落成默认源，所以「不检索」只能由
调用方显式传 `()` 表达，不会被误配触发。

## 4. R-3 Stage 08 取值

```python
_lit = getattr(config, "literature_search", None)
check_novelty(..., sources=getattr(_lit, "sources", None),
              deadline_s=getattr(_lit, "search_deadline_s", None))
```

用 `getattr` 是为了让以最小 config 构造的测试配置也能跑（缺字段 ⇒ 走默认）。

**F-6（P-371）· Stage 04 用独立预算，不复用 novelty 的 20 s**：

| 路径 | 字段 | 默认 | 理由 |
|---|---|---|---|
| Stage 08 novelty | `search_deadline_s` | 20 s | best-effort 附注，长尾必须收敛 |
| Stage 04 主检索 | `collect_deadline_s` | **0（不限）** | 主检索按展开查询数 × 每查询上限收敛；硬套 20 s 会砍召回，属质量回归而非修复 |

原状态是 Stage 04 干脆不传预算（F-6）。直接复用 20 s 看似统一，实际会静默削掉
Stage 04 的召回——因此新增独立字段，默认保持旧行为，需要限流的部署可显式配置。

## 5. T-1 断网落点（关键选择）

**断在源客户端层**（`search_openalex` / `search_semantic_scholar` / `search_arxiv`），
不是 `search_papers`：

| 方案 | 后果 |
|---|---|
| 断 `search_papers` | `test_rc_cache` 的缓存断言全红（它依赖真实 `search_papers`） |
| 断源客户端（**采用**） | 缓存逻辑仍真实执行；自带 `patch` 的测试后 patch 者胜，语义不被静默改写 |

残留代价：`search_papers_multi_query` 的 `inter_query_delay`（1.5 s × 2）仍在，
单次 novelty 约 3 s，但**可预期**。

## 6. 回退

R-1..R-4 各自是纯参数与默认值，删除即回到旧行为；T-1 删 fixture 即恢复出网
（会重新引入不可预期的慢，不是功能回归）。

## 7. 与既有约束的一致性

| 约束 | 处置 |
|---|---|
| 零新增依赖 | 只用 stdlib 与 pytest 自带 `monkeypatch` |
| 不改检索语义 | 默认源与去重逻辑未动；预算默认 20 s 仅收敛长尾 |
| 不改 evidence / gate 语义 | 未触碰 gate_registry 与任何 gate |
| 可独立回退 | 五个单元均可单独删除 |
