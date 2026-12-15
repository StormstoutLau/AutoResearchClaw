---
id: arc-retrieval-source-config-RESEARCH
type: design
version: 0.1
status: draft
date: 2026-12-16
depends: [arc-stage10-tooling-and-skills-RESEARCH]
upstream: arc-master-roadmap
---

# 调研（立项）：检索源可配置与单元测试断网（P-369）

> **触发**：`pytest tests/test_rc_executor.py` 全量在本机跑不完（12 分钟无完成），
> 一度被误判为死锁。**结论：不是死锁，是单元测试在打真实学术 API。**
> **Spec 步骤**：T1 小批（产品侧一处配置穿透 + 预算；测试侧一处 autouse 断网）。

## 1. 症状与判据

| 观测 | 读数 |
|---|---|
| 收集用例 | 212 |
| 进度 | 45% 用 150 s，之后 100 s 无新行 |
| 进程 CPU | 1.3–2.6 s（几乎不动）⇒ I/O 等待，非死算 |
| 单次 `check_novelty` | **56.4 s**（探针实测） |
| 外网连通 | S2 / arXiv / Crossref 均可达（0.07 / 0.10 / 1.38 s） |

探针输出给出因果链：

```text
queries 3
S2 rate-limited (429). Waiting 2.3s (attempt 1/3)...
S2 rate-limited (429). Waiting 4.7s (attempt 2/3)...
S2 circuit breaker TRIPPED after 3 consecutive 429s. Cooldown: 120s (trip #1). arXiv still active.
elapsed 56.4
```

## 2. 出网点清点

`test_rc_executor.py` 内 5 个用例会触发真实检索：2 个 `_execute_hypothesis_gen`
（L1615 / L1634）+ 3 个 `_execute_literature_collect`（L2323 / L2418 / L2520）。

关键事实：`_execute_hypothesis_gen` 的 novelty 检查是**无条件**执行的，
连 `llm=None` 也走一遍——所以「无 LLM」用例照样等一个网络往返。

## 3. 常量与预算

| 常量 | 值 | 位置 |
|---|---|---|
| `_RATE_LIMIT_SEC` | 1.5 s | `literature/semantic_scholar.py` L37 |
| `_MAX_RETRIES` | 3 | 同上 L38 |
| `_TIMEOUT_SEC` | 30 s | 同上 L40 |
| S2 熔断冷却 | 120 s → 600 s 封顶 | 同上 L47-48 |
| arXiv 熔断冷却 | 180 s → 600 s | `literature/arxiv_client.py` L40-41 |

3 个查询 × 1.5 s 间隔 + S2 两次退避 + 熔断记账 ≈ 56 s，且**随外部限流状态漂移**，
运行时间不可预期。

## 4. 配置面缺口（订正一处早前误判）

`config.literature_search.sources` **已被 Stage 04 使用**
（`stage_impls/_literature.py` L447-455 传 `sources=literature_config.sources`），
并非全链未读。真实缺口只有一处：

> `check_novelty`（Stage 08）不透传 `sources`，直接用检索模块硬编码的
> `_DEFAULT_SOURCES = ("openalex", "semantic_scholar", "arxiv")`。
> 运维无法让 novelty 检查绕开不健康的源，也没法给它设预算。

## 5. MCP 检索引擎候补（实测，非推测）

| 通路 | 结果 |
|---|---|
| `paper-search.search_openalex` | **正常**，秒级返回完整元数据 |
| `paper-search.search_semantic` | **空数组**（MCP 侧 S2 同样拿不到数据） |
| `english-search.search_academic` | **522**（Cloudflare 源站不可用） |
| `scholar-mirror.check_mirrors` | 9 个镜像 **5 可用**，延迟 1.3 / 2.0 / 4.5 / 5.0 s |

结论：**换 MCP 不会变好**——S2 是全链路共享的弱点，MCP 侧返回空；健康的是
OpenAlex，而它本就是检索源列表第一位。因此本批不做「改走 MCP」，只做
「让源可配置 + 给预算 + 测试断网」。（MCP 出站接线仍由 B-35 O-4 承载。）

## 6. 结论

1. 产品侧：`check_novelty` 接受并透传 `sources` / `deadline_s`；多查询循环按墙钟预算
   提前收敛；Stage 08 从 `config.literature_search` 取值。
2. 测试侧：`tests/conftest.py` 加 autouse fixture，在**源客户端层**短路三个后端。
   断点选在源客户端而非 `search_papers`，因为 `test_rc_cache` 依赖真实的
   `search_papers` 缓存逻辑，且自带 `patch` 的测试仍能覆盖本 fixture。
