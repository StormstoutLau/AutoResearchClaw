"""P-358 (B-35 P1): Stage 10 matched-skills overlay."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from researchclaw.pipeline import _helpers
from researchclaw.pipeline.code_agent import _compose_module_prompt_parts
from researchclaw.pipeline.stage_impls._code_generation import _stage10_skills_overlay


def _config(*, enabled: bool = True, max_chars: int = 1200) -> SimpleNamespace:
    return SimpleNamespace(
        experiment=SimpleNamespace(
            stage10_skills_overlay=enabled,
            stage10_skills_max_chars=max_chars,
        ),
        research=SimpleNamespace(topic="change point detection"),
    )


def test_overlay_is_skipped_when_disabled(monkeypatch) -> None:
    called = []

    def _boom(*a, **k):
        called.append(1)
        raise AssertionError("overlay builder must not run when disabled")

    monkeypatch.setattr(_helpers, "_get_evolution_overlay", _boom)
    assert _stage10_skills_overlay(Path("."), _config(enabled=False)) == ""
    assert called == []


def test_overlay_returns_builder_output(monkeypatch) -> None:
    monkeypatch.setattr(
        _helpers, "_get_evolution_overlay",
        lambda *a, **k: "## Matched Domain Skills\n- data-loading",
    )
    text = _stage10_skills_overlay(Path("."), _config())
    assert "data-loading" in text


def test_overlay_is_truncated_to_the_cap(monkeypatch) -> None:
    monkeypatch.setattr(
        _helpers, "_get_evolution_overlay", lambda *a, **k: "x" * 500,
    )
    text = _stage10_skills_overlay(Path("."), _config(max_chars=100))
    assert text.startswith("x" * 100)
    assert "truncated" in text
    assert len(text) < 500


def test_overlay_cap_zero_disables_truncation(monkeypatch) -> None:
    monkeypatch.setattr(
        _helpers, "_get_evolution_overlay", lambda *a, **k: "y" * 500,
    )
    text = _stage10_skills_overlay(Path("."), _config(max_chars=0))
    assert text == "y" * 500


def test_overlay_failure_is_swallowed(monkeypatch) -> None:
    def _boom(*a, **k):
        raise RuntimeError("registry unavailable")

    monkeypatch.setattr(_helpers, "_get_evolution_overlay", _boom)
    assert _stage10_skills_overlay(Path("."), _config()) == ""


def test_empty_overlay_keeps_prompt_unchanged() -> None:
    assert _compose_module_prompt_parts("BASE") == "BASE"
    assert _compose_module_prompt_parts("BASE", "", "") == "BASE"


def test_contract_block_precedes_skills() -> None:
    text = _compose_module_prompt_parts("BASE", "CONTRACT", "SKILLS")
    assert text == "BASE\n\nCONTRACT\n\nSKILLS"


def test_skills_only_appends_after_base() -> None:
    text = _compose_module_prompt_parts("BASE", "", "SKILLS")
    assert text == "BASE\n\nSKILLS"


def test_blueprint_phase_composes_overlay() -> None:
    """P-359 (O-1): Phase 1 must route its prompt through the same composer.

    A full ``_phase1_blueprint`` run needs a well-formed blueprint response and
    a fully populated agent config, which would test the harness rather than
    the injection.  The behaviour of the composer itself is covered above; this
    guard keeps the wiring from silently regressing.
    """
    import inspect

    from researchclaw.pipeline.code_agent import CodeAgent

    src = inspect.getsource(CodeAgent._phase1_blueprint)
    assert "self._skills_overlay" in src
    assert "_compose_module_prompt_parts" in src
    # The overlay must be applied before the model call, not after.
    assert src.index("_compose_module_prompt_parts") < src.index(
        "_chat_with_ladder"
    )
