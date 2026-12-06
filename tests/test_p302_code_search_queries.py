"""P-302: code search query normalization, fallback and degradation notes."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from researchclaw.agents.code_searcher import agent as agent_module
from researchclaw.agents.code_searcher.agent import (
    CodeSearchAgent,
    _normalize_query,
)
from researchclaw.agents.code_searcher.cache import SearchCache
from researchclaw.agents.code_searcher.github_client import RepoInfo


def _domain() -> SimpleNamespace:
    return SimpleNamespace(
        domain_id="generic",
        display_name="Generic",
        core_libraries=["scipy"],
        github_search_terms=[],
    )


def _repo(name: str, stars: int) -> RepoInfo:
    return RepoInfo(
        full_name=name,
        description="",
        stars=stars,
        language="Python",
        updated_at="",
        html_url="",
        default_branch="main",
        topics=[],
    )


class _FakeGitHub:
    """Minimal GitHub stand-in; records every repository query."""

    def __init__(
        self,
        results: dict[str, list[RepoInfo]],
        *,
        has_token: bool = False,
    ) -> None:
        self._results = results
        self.has_token = has_token
        self.calls: list[str] = []
        self.request_count = len(results)

    def search_repos(
        self,
        query: str,
        language: str = "Python",
        sort: str = "stars",
        max_results: int = 10,
    ) -> list[RepoInfo]:
        self.calls.append(query)
        return list(self._results.get(query, []))

    def search_code(self, *args: object, **kwargs: object) -> list[object]:
        return []

    def get_readme(self, repo_full_name: str) -> str | None:
        return None

    def get_repo_tree(self, repo_full_name: str, branch: str = "main") -> list[str]:
        return []

    def get_file_content(
        self, repo_full_name: str, path: str, max_size_kb: int = 100
    ) -> str | None:
        return None


def _patched_queries(monkeypatch: pytest.MonkeyPatch, queries: list[str]) -> None:
    monkeypatch.setattr(
        agent_module, "generate_search_queries", lambda **kwargs: list(queries)
    )


def test_normalize_query_strips_diacritics() -> None:
    assert (
        _normalize_query("scipy fréchet distance change point")
        == "scipy frechet distance change point"
    )


def test_normalize_query_drops_non_ascii_only() -> None:
    assert _normalize_query("内部动力学漂移监测") == ""


def test_search_uses_normalized_query(monkeypatch, tmp_path) -> None:
    _patched_queries(monkeypatch, ["scipy fréchet distance change point"])
    agent = CodeSearchAgent(llm=None, cache=SearchCache(tmp_path))
    agent._github = _FakeGitHub(
        {"scipy frechet distance change point": [_repo("acme/ref", 20)]}
    )

    result = agent.search(topic="t", domain=_domain())

    assert result.queries_used == ["scipy frechet distance change point"]
    assert [repo.full_name for repo in result.repos_found] == ["acme/ref"]
    assert "no_repositories_found" not in result.degradation


def test_repo_search_falls_back_to_later_query(monkeypatch, tmp_path) -> None:
    _patched_queries(monkeypatch, ["scipy fréchet", "tau kl divergence"])
    agent = CodeSearchAgent(llm=None, cache=SearchCache(tmp_path))
    fake = _FakeGitHub(
        {
            "scipy frechet": [],
            "tau kl divergence": [_repo("acme/tau-kl", 12)],
        }
    )
    agent._github = fake

    result = agent.search(topic="t", domain=_domain())

    assert fake.calls == ["scipy frechet", "tau kl divergence"]
    assert result.query_attempts == ["scipy frechet", "tau kl divergence"]
    assert [repo.full_name for repo in result.repos_found] == ["acme/tau-kl"]


def test_low_star_repo_kept_with_degradation(monkeypatch, tmp_path) -> None:
    _patched_queries(monkeypatch, ["tiny reference"])
    agent = CodeSearchAgent(llm=None, cache=SearchCache(tmp_path))
    agent._github = _FakeGitHub({"tiny reference": [_repo("tiny/ref", 1)]})

    result = agent.search(topic="t", domain=_domain())

    assert [repo.full_name for repo in result.repos_found] == ["tiny/ref"]
    assert "repos_below_star_threshold:tiny reference" in result.degradation


def test_zero_repos_records_degradation(monkeypatch, tmp_path) -> None:
    _patched_queries(monkeypatch, ["nothing matches"])
    agent = CodeSearchAgent(llm=None, cache=SearchCache(tmp_path))
    agent._github = _FakeGitHub({})

    result = agent.search(topic="t", domain=_domain())

    assert result.repos_found == []
    assert "no_repositories_found" in result.degradation
    assert "no_reference_code" in result.degradation


def test_no_token_records_degradation(monkeypatch, tmp_path) -> None:
    _patched_queries(monkeypatch, ["some query"])
    agent = CodeSearchAgent(llm=None, cache=SearchCache(tmp_path))
    agent._github = _FakeGitHub({}, has_token=False)

    result = agent.search(topic="t", domain=_domain())

    assert "code_search_skipped_no_token" in result.degradation
