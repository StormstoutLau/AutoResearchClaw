"""Tests for P-273 review-driven backflow."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from researchclaw.config import RCConfig
from researchclaw.pipeline import runner
from researchclaw.pipeline.review_backflow import (
    assess_convergence,
    build_revision_plan,
    classify_issue,
    render_revision_plan,
    version_review_round,
)
from researchclaw.pipeline.stages import Stage


def _issue(
    issue_id: str,
    problem: str,
    severity: str = "major",
    section: str = "",
    action: str = "fix it",
) -> dict:
    return {
        "id": issue_id,
        "severity": severity,
        "section": section,
        "problem": problem,
        "required_action": action,
    }


def _panel(*issues: dict, decision: str = "major_revision") -> dict:
    return {
        "schema_version": 1,
        "decision": decision,
        "reports": [
            {"reviewer_id": "A", "role": "methodology", "issues": list(issues)}
        ],
    }


def _write_panel(run_dir: Path, panel: dict, *, version: int | None = None) -> None:
    stage = f"stage-18_v{version}" if version is not None else "stage-18"
    path = run_dir / stage
    path.mkdir(parents=True, exist_ok=True)
    (path / "review_panel.json").write_text(
        json.dumps(panel), encoding="utf-8"
    )


@pytest.mark.parametrize(
    ("issue", "expected"),
    [
        (_issue("A-1", "Missing baseline experiment and dataset split"), "experiment"),
        (_issue("A-2", "No confidence interval or significance test"), "analysis"),
        (_issue("A-3", "The hypothesis is not falsifiable"), "hypothesis"),
        (_issue("A-4", "Related work omits key citations"), "literature"),
        (_issue("A-5", "Abstract has clarity and grammar problems"), "paper"),
        (_issue("A-6", "Something else entirely"), "paper"),
    ],
)
def test_classify_issue(issue: dict, expected: str) -> None:
    assert classify_issue(issue) == expected


def test_build_revision_plan_maps_targets_and_picks_earliest_rollback() -> None:
    panel = _panel(
        _issue("A-1", "Missing baseline experiment and dataset split"),
        _issue("A-2", "No confidence interval or significance test"),
        _issue("A-3", "Abstract clarity is poor", severity="minor"),
    )
    plan = build_revision_plan(panel, round_no=1, max_rounds=2, enabled=True)

    assert plan["major_count"] == 2
    assert plan["counts_by_category"] == {
        "experiment": 1,
        "analysis": 1,
        "paper": 1,
    }
    assert plan["rollback"] == {
        "allowed": True,
        "target_stage": int(Stage.EXPERIMENT_RUN),
        "target_name": "EXPERIMENT_RUN",
        "reason": "major_issues",
    }
    categories = {entry["id"]: entry["category"] for entry in plan["issues"]}
    assert categories == {"A-1": "experiment", "A-2": "analysis", "A-3": "paper"}


def test_literature_only_major_does_not_rollback() -> None:
    panel = _panel(_issue("A-1", "Related work omits key citations"))
    plan = build_revision_plan(panel, round_no=1, enabled=True)
    assert plan["rollback"]["allowed"] is False
    assert plan["rollback"]["reason"] == "no_rollback_target"


def test_convergence_requires_no_new_major_and_fewer_majors() -> None:
    previous = _panel(
        _issue("A-1", "Missing baseline experiment"),
        _issue("A-2", "No significance test"),
    )
    improved = _panel(_issue("A-1", "Missing baseline experiment"))
    worse = _panel(
        _issue("A-1", "Missing baseline experiment"),
        _issue("A-3", "New dataset leakage problem"),
    )
    clean = _panel()

    assert assess_convergence(previous, improved)["converged"] is True
    assert assess_convergence(previous, worse)["converged"] is False
    assert assess_convergence(previous, worse)["new_major"] == 1
    assert assess_convergence(previous, clean)["converged"] is True
    assert assess_convergence(None, _panel())["converged"] is True
    assert assess_convergence(None, previous)["converged"] is False


def test_max_rounds_blocks_rollback() -> None:
    panel = _panel(_issue("A-1", "Missing baseline experiment"))
    plan = build_revision_plan(panel, round_no=3, max_rounds=2, enabled=True)
    assert plan["rollback"]["allowed"] is False
    assert plan["rollback"]["reason"] == "max_rounds_exhausted"


def test_render_revision_plan_lists_issues_and_decision() -> None:
    plan = build_revision_plan(
        _panel(_issue("A-1", "Missing baseline experiment")),
        round_no=1,
        enabled=True,
    )
    text = render_revision_plan(plan)
    assert "Review Revision Plan (round 1/2)" in text
    assert "A-1" in text
    assert "EXPERIMENT_RUN" in text


def _backflow_config(enabled: bool, max_rounds: int = 2) -> SimpleNamespace:
    return SimpleNamespace(
        review_backflow=SimpleNamespace(enabled=enabled, max_rounds=max_rounds)
    )


def test_plan_disabled_writes_plan_but_no_history(tmp_path: Path) -> None:
    _write_panel(tmp_path, _panel(_issue("A-1", "Missing baseline experiment")))
    plan = runner._plan_review_backflow(tmp_path, _backflow_config(False))

    assert plan is not None
    assert plan["rollback"]["allowed"] is False
    assert plan["rollback"]["reason"] == "disabled"
    assert (tmp_path / "revision_plan.json").exists()
    assert not (tmp_path / "revision_history.json").exists()


def test_plan_enabled_records_history_and_allows_rollback(tmp_path: Path) -> None:
    _write_panel(tmp_path, _panel(_issue("A-1", "Missing baseline experiment")))
    plan = runner._plan_review_backflow(tmp_path, _backflow_config(True))

    assert plan is not None
    assert plan["round"] == 1
    assert plan["rollback"]["allowed"] is True
    history = json.loads((tmp_path / "revision_history.json").read_text())
    assert len(history) == 1
    assert history[0]["status"] == "rollback"
    assert history[0]["target_stage"] == int(Stage.EXPERIMENT_RUN)


def test_plan_stops_after_history_max_rounds(tmp_path: Path) -> None:
    _write_panel(tmp_path, _panel(_issue("A-1", "Missing baseline experiment")))
    history = [
        {"round": 1, "status": "rollback"},
        {"round": 2, "status": "rollback"},
    ]
    (tmp_path / "revision_history.json").write_text(
        json.dumps(history), encoding="utf-8"
    )
    plan = runner._plan_review_backflow(tmp_path, _backflow_config(True))
    assert plan is not None
    assert plan["round"] == 3
    assert plan["rollback"]["allowed"] is False
    assert json.loads((tmp_path / "revision_history.json").read_text())[-1][
        "status"
    ] == "non_converged"


def test_plan_reads_previous_versioned_panel_for_convergence(tmp_path: Path) -> None:
    previous = _panel(
        _issue("A-1", "Missing baseline experiment"),
        _issue("A-2", "No significance test"),
    )
    _write_panel(tmp_path, previous, version=1)
    _write_panel(tmp_path, _panel(_issue("A-1", "Missing baseline experiment")))
    (tmp_path / "revision_history.json").write_text(
        json.dumps([{"round": 1, "status": "rollback"}]), encoding="utf-8"
    )

    plan = runner._plan_review_backflow(tmp_path, _backflow_config(True))
    assert plan is not None
    assert plan["round"] == 2
    assert plan["convergence"]["converged"] is True
    assert plan["rollback"]["allowed"] is False
    assert plan["rollback"]["reason"] == "converged"


def test_version_review_round_renames_stage_18_and_19(tmp_path: Path) -> None:
    _write_panel(tmp_path, _panel())
    stage19 = tmp_path / "stage-19"
    stage19.mkdir()
    (stage19 / "paper_revised.md").write_text("revised", encoding="utf-8")

    version_review_round(tmp_path, 1)

    assert (tmp_path / "stage-18_v1" / "review_panel.json").exists()
    assert (tmp_path / "stage-19_v1" / "paper_revised.md").exists()
    assert not (tmp_path / "stage-18").exists()
    assert not (tmp_path / "stage-19").exists()


def test_parse_review_backflow_config(tmp_path: Path) -> None:
    data = {
        "project": {"name": "p273", "mode": "docs-first"},
        "research": {"topic": "t"},
        "runtime": {"timezone": "UTC"},
        "notifications": {"channel": "local"},
        "knowledge_base": {"backend": "markdown", "root": str(tmp_path / "kb")},
        "openclaw_bridge": {},
        "llm": {
            "provider": "openai-compatible",
            "base_url": "http://localhost:1234/v1",
            "api_key": "inline",
            "api_key_env": "RC_TEST_KEY",
        },
        "review_backflow": {"enabled": True, "max_rounds": 3},
    }
    config = RCConfig.from_dict(data, project_root=tmp_path, check_paths=False)
    assert config.review_backflow.enabled is True
    assert config.review_backflow.max_rounds == 3


def test_stage19_injects_revision_plan(tmp_path: Path, monkeypatch) -> None:
    from researchclaw.pipeline.stage_impls import _review_publish as review_publish

    run_dir = tmp_path
    stage_dir = run_dir / "stage-19"
    stage_dir.mkdir()
    (run_dir / "stage-17").mkdir()
    (run_dir / "stage-17" / "paper_draft.md").write_text(
        "# Draft\n\nOriginal text.", encoding="utf-8"
    )
    (run_dir / "stage-18").mkdir()
    (run_dir / "stage-18" / "reviews.md").write_text(
        "# Reviews\n\nNeeds work.", encoding="utf-8"
    )
    plan = build_revision_plan(
        _panel(_issue("A-1", "Missing baseline experiment")),
        round_no=1,
        enabled=True,
    )
    (run_dir / "revision_plan.json").write_text(
        json.dumps(plan), encoding="utf-8"
    )

    captured: dict[str, str] = {}

    class _Response:
        content = "# Draft\n\nRevised text."

    def fake_chat(llm, system, user, **kwargs):
        _ = llm, system, kwargs
        captured["user"] = user
        return _Response()

    monkeypatch.setattr(review_publish, "_chat_with_prompt", fake_chat)
    config = SimpleNamespace(research=SimpleNamespace(topic="t"))

    result = review_publish._execute_paper_revision(
        stage_dir, run_dir, config, None, llm=object()
    )

    assert "Review Revision Plan" in captured["user"]
    assert "A-1" in captured["user"]
    assert "revision_plan.json" in result.artifacts
    assert (stage_dir / "revision_plan.json").exists()
