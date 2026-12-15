"""P-369: 检索源可配置 + 单元测试断网。

两块证据：
  * 产品侧 —— `check_novelty` 接受 `sources` / `deadline_s` 并透传到
    `search_papers_multi_query`；后者在预算耗尽时停止并返回已取结果。
  * 测试侧 —— `tests/conftest.py` 的 autouse fixture 把三个源客户端短路，
    单元测试不出网，同时不破坏 `test_rc_cache` 依赖的真实 `search_papers` 逻辑。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from researchclaw.config import LiteratureSearchConfig, _parse_literature_search_config
from researchclaw.literature import novelty, search


def test_config_default_carries_a_wall_clock_budget() -> None:
    assert LiteratureSearchConfig.search_deadline_s == 20.0
    parsed = _parse_literature_search_config({})
    assert parsed.search_deadline_s == 20.0
    assert parsed.sources == ("openalex", "semantic_scholar", "arxiv")


def test_config_accepts_sources_and_budget_overrides() -> None:
    parsed = _parse_literature_search_config(
        {"sources": "openalex, arxiv", "search_deadline_s": 5},
    )
    assert parsed.sources == ("openalex", "arxiv")
    assert parsed.search_deadline_s == 5.0


def test_config_rejects_negative_budget() -> None:
    parsed = _parse_literature_search_config({"search_deadline_s": -3})
    assert parsed.search_deadline_s == 0.0


def test_search_budget_only_forwards_explicit_values() -> None:
    assert novelty._search_budget(None, None) == {}
    assert novelty._search_budget(["openalex"], None) == {"sources": ("openalex",)}
    assert novelty._search_budget(None, 7.0) == {"deadline_s": 7.0}


def test_empty_sources_means_search_nothing() -> None:
    """F-7（P-371）：空序列是「显式不检索」，与 None（沿用默认源）语义不同。"""
    assert novelty._search_budget((), None) == {"sources": ()}


def test_collect_deadline_defaults_to_unbounded() -> None:
    """F-6（P-371）：主检索默认不设预算，避免砍召回。"""
    assert LiteratureSearchConfig.collect_deadline_s == 0.0
    assert _parse_literature_search_config({}).collect_deadline_s == 0.0
    parsed = _parse_literature_search_config({"collect_deadline_s": 90})
    assert parsed.collect_deadline_s == 90.0
    assert _parse_literature_search_config({"collect_deadline_s": -1}).collect_deadline_s == 0.0


def test_stage04_forwards_collect_deadline() -> None:
    """F-6：预算必须真的接到 Stage 04 的检索调用上，否则配置形同虚设。"""
    source = (
        Path(__file__).resolve().parents[1]
        / "researchclaw" / "pipeline" / "stage_impls" / "_literature.py"
    ).read_text(encoding="utf-8")
    call = source.index("papers = search_papers_multi_query(")
    window = source[call:call + 900]
    assert "deadline_s=literature_config.collect_deadline_s" in window


class _FakeClock:
    """替代 `search.time`，让预算判定可精确控制（不碰真实 time 模块）。"""

    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def test_search_papers_multi_query_stops_when_budget_is_spent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """首个查询耗掉 10 s > 预算 5 s ⇒ 第二个查询不再发起。"""
    calls: list[str] = []
    clock = _FakeClock()

    def fake_search_papers(query, **kwargs):  # noqa: ANN001, ANN003
        calls.append(query)
        clock.now += 10.0
        return []

    monkeypatch.setattr(search, "search_papers", fake_search_papers)
    monkeypatch.setattr(search, "time", clock)

    search.search_papers_multi_query(
        ["q1", "q2", "q3"], sources=("openalex",), deadline_s=5.0, inter_query_delay=0.0,
    )
    assert calls == ["q1"]


def test_search_papers_multi_query_runs_everything_without_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    clock = _FakeClock()
    monkeypatch.setattr(
        search, "search_papers",
        lambda query, **kwargs: calls.append(query) or [],
    )
    monkeypatch.setattr(search, "time", clock)

    search.search_papers_multi_query(["q1", "q2"], sources=("openalex",), inter_query_delay=0.0)
    assert calls == ["q1", "q2"]


def test_check_novelty_forwards_sources_and_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict = {}

    def fake_multi(query=None, **kwargs):  # noqa: ANN001, ANN003
        captured.update(kwargs)
        return []

    monkeypatch.setattr(
        "researchclaw.literature.search.search_papers_multi_query", fake_multi,
    )
    report = novelty.check_novelty(
        topic="change point detection",
        hypotheses_text="## H1\nTest hypothesis",
        sources=("openalex",),
        deadline_s=3.0,
    )
    assert captured["sources"] == ("openalex",)
    assert captured["deadline_s"] == 3.0
    assert report["novelty_score"] == 1.0


def test_check_novelty_without_sources_keeps_module_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict = {}

    def fake_multi(query=None, **kwargs):  # noqa: ANN001, ANN003
        captured.update(kwargs)
        return []

    monkeypatch.setattr(
        "researchclaw.literature.search.search_papers_multi_query", fake_multi,
    )
    novelty.check_novelty(topic="t", hypotheses_text="## H1\nh")
    assert "sources" not in captured
    assert "deadline_s" not in captured


def test_synthesis_stage_passes_configured_sources_and_budget() -> None:
    """接线守卫：Stage 08 必须把配置里的源与预算传下去，否则配置形同虚设。"""
    source = (
        Path(__file__).resolve().parents[1]
        / "researchclaw" / "pipeline" / "stage_impls" / "_synthesis.py"
    ).read_text(encoding="utf-8")
    call = source.index("novelty_report = check_novelty(")
    window = source[call:call + 700]
    assert 'sources=getattr(_lit, "sources", None)' in window
    assert 'deadline_s=getattr(_lit, "search_deadline_s", None)' in window


def test_literature_source_clients_are_offline() -> None:
    """autouse fixture 生效：三个源客户端在未显式 patch 时都返回空。

    范围仅限 `researchclaw.literature.search` 内的三个源客户端；
    `trends/feeds.py` 等直连路径不在覆盖内（见 conftest 与 CHECKLIST O-2）。
    """
    assert search.search_openalex("q") == []
    assert search.search_semantic_scholar("q") == []
    assert search.search_arxiv("q") == []


def test_offline_fixture_does_not_break_cache_logic() -> None:
    """断网落在源客户端层：`search_papers` 本身仍被真实执行（返回空而非报错）。"""
    assert search.search_papers("q", limit=5) == []
