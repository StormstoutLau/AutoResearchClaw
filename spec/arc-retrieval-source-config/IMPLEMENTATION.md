---
id: arc-retrieval-source-config-IMPLEMENTATION
type: design
version: 1.1
status: verified
date: 2026-12-16
depends: [arc-retrieval-source-config-DESIGN]
upstream: arc-retrieval-source-config-DESIGN
---

# 实施：五处改动 + 测试断网

> **Spec 步骤**：T1。改动面全部为参数、默认值与一个 fixture，无结构性重构。

## 1. 改动清单

| # | 文件 | 改动 |
|---|---|---|
| 1 | [search.py](../../researchclaw/literature/search.py) | `search_papers_multi_query` 增 `deadline_s: float \| None = None`；循环开头判预算，耗尽则 `logger.warning` 后 `break`，返回已取结果 |
| 2 | [novelty.py](../../researchclaw/literature/novelty.py) | `check_novelty` 增 `sources` / `deadline_s`；新增 `_search_budget()` 只在显式给定时放进 kwargs |
| 3 | [_synthesis.py](../../researchclaw/pipeline/stage_impls/_synthesis.py) | Stage 08 从 `config.literature_search` 取 `sources` 与 `search_deadline_s`，用 `getattr` 容忍最小配置 |
| 4 | [config.py](../../researchclaw/config.py) | `LiteratureSearchConfig.search_deadline_s: float = 20.0`；解析时 `max(0.0, _safe_float(...))` |
| 5 | [conftest.py](../../tests/conftest.py) | autouse fixture 把 `search_openalex` / `search_semantic_scholar` / `search_arxiv` 短路成 `[]` |
| 6 | [config.py](../../researchclaw/config.py) + [_literature.py](../../researchclaw/pipeline/stage_impls/_literature.py) | P-371/F-6：新增 `collect_deadline_s`（默认 0 = 不限）并接到 Stage 04 的 `search_papers_multi_query` 调用 |
| 7 | [novelty.py](../../researchclaw/literature/novelty.py) | P-371/F-7：`_search_budget` 改用 `is not None`，空序列表达「显式不检索」 |

## 2. 部署注意

- **运维可自救**：配置 `literature_search.sources: [openalex, arxiv]` 即可让 Stage 04 与
  Stage 08 同时绕开 Semantic Scholar；`search_deadline_s: 0` 关闭预算。
- **配了 key 更好**：有 `S2_API_KEY` 时 S2 请求间隔从 1.5 s 降到 0.3 s，但这不是
  代码问题，本批不含。
- 预算默认 20 s：比实测单次 56.4 s 紧，会截断长尾；若某环境确实需要更多查询，
  显式调大即可。

## 3. 读数

| 项 | 改动前 | 改动后 |
|---|---|---|
| `pytest tests/test_rc_executor.py` | 12 分钟未完成（多轮熔断等待） | **212 passed / 46.50 s** |
| `pytest tests/test_rc_cache.py tests/test_rc_novelty.py` | 通过 | **52 passed / 0.93 s** |
| 定向 `test_p369` | — | **11 passed / 2.09 s** |

## 4. 回退

删除对应参数 / 字段 / fixture 即回到旧行为；无数据迁移、无落盘格式变更。
