# conftest.py — shared pytest fixtures for researchclaw tests
"""共享 pytest fixture。

P-369：文献检索的三个**源客户端**在测试中不出网。此前 `test_rc_executor.py`
的 5 个用例会打真实学术 API，单次 `check_novelty` 实测 56.4 s（S2 无 key 时 429
重试后熔断 120 s，冷却上限 600 s），使全量运行时间取决于外部限流状态。

**覆盖范围（勿过度声明）**：只覆盖 `researchclaw.literature.search` 模块内的
`search_openalex` / `search_semantic_scholar` / `search_arxiv`。以下路径不在本
fixture 范围内，仍可能出网：
  * `researchclaw/trends/feeds.py`（直接 import 源客户端，不经 search）；
  * `researchclaw/web/*`、`researchclaw/llm/client.py`、`researchclaw/hitl/notify.py`
    等其它 HTTP 客户端。
这些路径的测试目前各自 mock，未依赖本 fixture。

断点落在**源客户端层**而不是 `search_papers`：
  * `search_papers` 的缓存逻辑仍被真实执行（`test_rc_cache` 依赖它）；
  * 自带 `patch("...search_semantic_scholar")` 的测试仍然覆盖本 fixture（后 patch
    者胜），不会被静默改写语义。
"""

from __future__ import annotations

import pytest

_SOURCE_TARGETS = (
    "researchclaw.literature.search.search_openalex",
    "researchclaw.literature.search.search_semantic_scholar",
    "researchclaw.literature.search.search_arxiv",
)


@pytest.fixture(autouse=True)
def _offline_literature_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    """把三个检索源客户端短路成空结果，杜绝单元测试出网。"""
    for target in _SOURCE_TARGETS:
        monkeypatch.setattr(target, lambda *args, **kwargs: [])
