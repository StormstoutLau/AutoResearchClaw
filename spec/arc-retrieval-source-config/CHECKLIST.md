---
id: arc-retrieval-source-config-CHECKLIST
type: design
version: 1.1
status: accepted
date: 2026-12-16
depends: [arc-retrieval-source-config-IMPLEMENTATION]
upstream: arc-retrieval-source-config-IMPLEMENTATION
---

# 验收清单：检索源可配置 + 测试断网

> **Spec 步骤**：T1。逐项绑定 E1 证据。

## 1. 功能验收

| # | 验收项 | 证据 | 结论 |
|---|---|---|---|
| C-1 | `check_novelty` 透传 `sources` / `deadline_s` | `test_check_novelty_forwards_sources_and_budget`；[novelty.py](../../researchclaw/literature/novelty.py) | ✅ |
| C-2 | 未显式给定时不覆盖模块默认源（默认值单点定义） | `test_search_budget_only_forwards_explicit_values`、`test_check_novelty_without_sources_keeps_module_default` | ✅ |
| C-3 | 多查询循环按墙钟预算提前收敛并返回已取结果 | `test_search_papers_multi_query_stops_when_budget_is_spent`；[_search.py](../../researchclaw/literature/search.py) | ✅ |
| C-4 | 无预算时行为不变（跑完所有查询） | `test_search_papers_multi_query_runs_everything_without_budget` | ✅ |
| C-5 | 配置字段默认 20 s、可覆盖、负值归零 | `test_config_default_carries_a_wall_clock_budget`、`test_config_accepts_sources_and_budget_overrides`、`test_config_rejects_negative_budget` | ✅ |
| C-6 | Stage 08 把配置真正传下去（防「配置形同虚设」） | `test_synthesis_stage_passes_configured_sources_and_budget`（源码级守卫） | ✅ |
| C-7 | **三个文献源客户端**在单元测试中不出网（范围限定见 O-2） | `test_literature_source_clients_are_offline`；[conftest.py](../../tests/conftest.py) | ✅ |
| C-8 | 断网不破坏 `search_papers` 缓存逻辑 | `test_offline_fixture_does_not_break_cache_logic`；`pytest tests/test_rc_cache.py` **52 passed 含 novelty** | ✅ |
| C-9 | Stage 04 独立预算（P-371/F-6） | `test_collect_deadline_defaults_to_unbounded`（默认 0、可覆盖、负值归零）、`test_stage04_forwards_collect_deadline`（源码级守卫） | ✅ |
| C-10 | 空源 = 显式不检索（P-371/F-7） | `test_empty_sources_means_search_nothing` | ✅ |

## 2. 测试与回归

| 项 | 读数 |
|---|---|
| 定向 `test_p369` | **11 passed**（2.09 s） |
| `test_rc_executor.py` 全量 | **212 passed / 46.50 s**（改动前 12 分钟未完成） |
| `test_rc_cache.py + test_rc_novelty.py` | **52 passed / 0.93 s** |
| 依赖 | 零新增第三方依赖 |

## 3. 与 DESIGN 的偏差（已回写）

| # | 偏差 | 处置 |
|---|---|---|
| E-1 | RESEARCH 早前误判「`literature_search.sources` 全链未被读取」 | 已订正：Stage 04 一直在用（`_literature.py` L447-455），缺口只在 Stage 08 的 novelty 一路（RESEARCH §4） |
| E-2 | 断网落点从「`search_papers` 层」改为「源客户端层」 | `test_rc_cache` 依赖真实 `search_papers` 缓存逻辑，断在上层会误伤（DESIGN §5） |

## 4. 未覆盖与风险

| # | 事项 | 处置 |
|---|---|---|
| O-1 | 预算拦不住**单个查询内部**的 S2 重试链（`_MAX_RETRIES × _TIMEOUT_SEC`） | 已在 DESIGN §2 显式声明；缓解手段是配置 `sources` 直接关掉该源，效果更强。下推到 HTTP 重试层属后续批 |
| O-2 | 断网 fixture 的**生效范围**仅限 `researchclaw.literature.search` 内的三个源客户端。直连源客户端的 `trends/feeds.py`（L97/L121/L152）、以及 `web/*`、`llm/client.py`、`hitl/notify.py` 等其它 HTTP 客户端仍可能出网；这些路径的测试目前各自 mock，未依赖本 fixture | 若将来要覆盖全仓，须在 fixture 登记更多 target 或引入网络沙箱；需联网验证的测试另批登记 `@pytest.mark.live`。原 C-7 曾写作「单元测试不出网」，属过度声明，已按本条收敛 |
| O-3 | 现场仍需 `S2_API_KEY` 才能吃到 S2 的完整配额 | 配置项早已存在（`s2_api_key_env`），非代码问题；本批未改 |
