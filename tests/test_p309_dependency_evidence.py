"""P-309: offline dependency evidence."""

from __future__ import annotations

from researchclaw.agents import dependency_evidence as dep


def test_mentioned_packages_matches_installed(monkeypatch) -> None:
    monkeypatch.setattr(
        dep, "_installed_modules",
        lambda: {"torch": "torch", "scipy": "scipy", "json": "json"},
    )
    assert dep.mentioned_packages("Use SciPy then torch") == ["torch", "scipy"]
    assert dep.mentioned_packages("nothing relevant") == []


def test_build_dependency_evidence_renders_signatures(monkeypatch) -> None:
    monkeypatch.setattr(dep, "_installed_modules", lambda: {"numpy": "numpy"})
    monkeypatch.setattr(dep, "mentioned_packages", lambda text, limit=4: ["numpy"])
    monkeypatch.setattr(
        dep, "_distribution_summary", lambda name: ("1.26.0", "Array library"),
    )
    monkeypatch.setattr(
        dep, "module_signatures",
        lambda module, limit=6: ["numpy.zeros(shape, dtype=...)"],
    )
    rendered = dep.build_dependency_evidence("numpy experiment")
    assert "## Installed dependency API reference" in rendered
    assert "### numpy 1.26.0 — Array library" in rendered
    assert "- numpy.zeros(shape, dtype=...)" in rendered


def test_build_dependency_evidence_budget(monkeypatch) -> None:
    monkeypatch.setattr(dep, "_installed_modules", lambda: {"numpy": "numpy"})
    monkeypatch.setattr(dep, "mentioned_packages", lambda text, limit=4: ["numpy"])
    monkeypatch.setattr(dep, "_distribution_summary", lambda name: ("1.0", ""))
    monkeypatch.setattr(
        dep, "module_signatures",
        lambda module, limit=6: ["numpy.foo(" + "x" * 50 + ")" for _ in range(20)],
    )
    rendered = dep.build_dependency_evidence("numpy", max_chars=200)
    assert len(rendered) <= 202
    assert rendered.endswith("…")


def test_build_dependency_evidence_empty_when_unmentioned(monkeypatch) -> None:
    monkeypatch.setattr(dep, "mentioned_packages", lambda text, limit=4: [])
    assert dep.build_dependency_evidence("no packages here") == ""


def test_module_signatures_reads_a_real_module() -> None:
    signatures = dep.module_signatures("json", limit=2)
    assert signatures
    assert all(item.startswith("json.") for item in signatures)
