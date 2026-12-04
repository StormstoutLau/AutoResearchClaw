"""Tests for P-274 hypothesis branch exploration."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from researchclaw.config import RCConfig
from researchclaw.pipeline.branches import (
    BRANCH_STAGES,
    BranchRecord,
    parse_hypotheses,
    run_branches,
    select_winner,
)
from researchclaw.pipeline.stages import Stage, StageStatus

_HYPOTHESES = """# Hypotheses

## H1
Increasing protocol control improves metric stability.

## H2
Robustness-aware objectives improve out-of-domain performance.

## H3
The combined approach wins under a fixed compute budget.

## Generated
2026-12-04T00:00:00+00:00
"""

_METRIC_BY_HEADING = {"H1": 0.71, "H2": 0.93, "H3": 0.55}


def _base_config(tmp_path: Path, branches: dict | None = None) -> dict:
    data = {
        "project": {"name": "branch-test", "mode": "docs-first"},
        "research": {"topic": "branch testing"},
        "runtime": {"timezone": "UTC"},
        "notifications": {"channel": "local"},
        "knowledge_base": {"backend": "markdown", "root": str(tmp_path / "kb")},
        "openclaw_bridge": {},
        "llm": {
            "provider": "openai-compatible",
            "base_url": "http://localhost:1234/v1",
            "api_key_env": "RC_TEST_KEY",
            "api_key": "inline",
        },
    }
    if branches is not None:
        data["branches"] = branches
    return data


def _settings(**overrides):
    values = {
        "enabled": True,
        "max_branches": 2,
        "budget_usd": 0.0,
        "manual_branch": "",
        "metric_weight": 0.7,
        "quality_weight": 0.2,
        "cost_weight": 0.1,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _branch_config(**overrides):
    return SimpleNamespace(
        branches=_settings(**overrides),
        experiment=SimpleNamespace(
            metric_key="accuracy", metric_direction="maximize"
        ),
        research=SimpleNamespace(topic="branch testing"),
    )


def _fake_execute(stage, *, run_dir, run_id, config, adapters, auto_approve_gates):
    stage_dir = Path(run_dir) / f"stage-{int(stage):02d}"
    stage_dir.mkdir(parents=True, exist_ok=True)
    if stage == Stage.CODE_GENERATION:
        hypothesis = (
            Path(run_dir) / "stage-08" / "hypotheses.md"
        ).read_text(encoding="utf-8")
        (stage_dir / "hypothesis.txt").write_text(hypothesis, encoding="utf-8")
    if stage == Stage.EXPERIMENT_RUN:
        heading = (
            Path(run_dir) / "stage-08" / "hypotheses.md"
        ).read_text(encoding="utf-8")
        key = next((h for h in _METRIC_BY_HEADING if h in heading), "H1")
        runs = stage_dir / "runs"
        runs.mkdir(parents=True, exist_ok=True)
        (runs / "results.json").write_text(
            json.dumps({"metrics": {"accuracy": _METRIC_BY_HEADING[key]}}),
            encoding="utf-8",
        )
    return SimpleNamespace(status=StageStatus.DONE, error="", artifacts=())


def _seed_run(run_dir: Path) -> None:
    (run_dir / "stage-08").mkdir(parents=True)
    (run_dir / "stage-08" / "hypotheses.md").write_text(
        _HYPOTHESES, encoding="utf-8"
    )
    (run_dir / "stage-09").mkdir(parents=True)
    (run_dir / "stage-09" / "exp_plan.yaml").write_text(
        "metric: accuracy\n", encoding="utf-8"
    )
    (run_dir / "stage-01").mkdir(parents=True)
    (run_dir / "stage-01" / "hardware_profile.json").write_text(
        "{}", encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# Parsing and selection
# ---------------------------------------------------------------------------

def test_parse_hypotheses_respects_limit_and_skips_timestamp() -> None:
    candidates = parse_hypotheses(_HYPOTHESES, max_branches=2)
    assert [c.branch_id for c in candidates] == ["b1", "b2"]
    assert "protocol control" in candidates[0].hypothesis
    assert "Generated" not in candidates[1].hypothesis


def test_parse_hypotheses_numbered_fallback() -> None:
    text = "1. First idea\n2. Second idea\n"
    candidates = parse_hypotheses(text, max_branches=3)
    assert [c.branch_id for c in candidates] == ["b1", "b2"]


def _record(branch_id: str, metric: float, quality: float = 1.0) -> BranchRecord:
    return BranchRecord(
        branch_id=branch_id,
        hypothesis=branch_id,
        directory=branch_id,
        status="done",
        stages_done=[10, 11, 12, 13],
        primary_metric=metric,
        quality_score=quality,
    )


def test_select_winner_maximize_and_manual_override() -> None:
    records = [_record("b1", 0.5), _record("b2", 0.9)]
    assert select_winner(records).branch_id == "b2"
    assert select_winner(records, manual_branch="b1").branch_id == "b1"


def test_select_winner_minimize() -> None:
    records = [_record("b1", 0.5), _record("b2", 0.9)]
    assert select_winner(records, metric_direction="minimize").branch_id == "b1"


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

def test_run_branches_isolates_and_merges_winner(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    _seed_run(run_dir)
    config = _branch_config(max_branches=2)

    selection = run_branches(
        run_dir=run_dir,
        run_id="r1",
        config=config,
        adapters=None,
        execute=_fake_execute,
    )

    assert selection is not None
    assert selection["winner"] == "b2"
    assert selection["merged"] is True

    # Each branch kept its own hypothesis and its own Stage 10-13 outputs.
    for branch in ("b1", "b2"):
        branch_dir = run_dir / "branches" / branch
        for stage in BRANCH_STAGES:
            assert (branch_dir / f"stage-{int(stage):02d}").is_dir()
        hypothesis = (branch_dir / "stage-08" / "hypotheses.md").read_text(
            encoding="utf-8"
        )
        assert hypothesis.count("## b") == 1

    # The main run's hypotheses were never mutated by the branch injection.
    assert "## H1" in (run_dir / "stage-08" / "hypotheses.md").read_text(
        encoding="utf-8"
    )

    merged = json.loads(
        (run_dir / "stage-12" / "runs" / "results.json").read_text(encoding="utf-8")
    )
    assert merged["metrics"]["accuracy"] == pytest.approx(0.93)
    assert json.loads(
        (run_dir / "branches" / "selection.json").read_text(encoding="utf-8")
    )["winner"] == "b2"


def test_run_branches_disabled_is_a_noop(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    _seed_run(run_dir)
    config = _branch_config(enabled=False)

    assert (
        run_branches(
            run_dir=run_dir,
            run_id="r1",
            config=config,
            adapters=None,
            execute=_fake_execute,
        )
        is None
    )
    assert not (run_dir / "branches").exists()


def test_run_branches_falls_back_when_no_branch_reaches_stage12(
    tmp_path: Path,
) -> None:
    run_dir = tmp_path / "run"
    _seed_run(run_dir)
    config = _branch_config(max_branches=2)

    def _failing_execute(stage, **kwargs):
        return SimpleNamespace(status=StageStatus.FAILED, error="boom", artifacts=())

    assert (
        run_branches(
            run_dir=run_dir,
            run_id="r1",
            config=config,
            adapters=None,
            execute=_failing_execute,
        )
        is None
    )
    assert not (run_dir / "stage-12").exists()


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

def test_branches_config_defaults_off(tmp_path: Path) -> None:
    config = RCConfig.from_dict(
        _base_config(tmp_path), project_root=tmp_path, check_paths=False
    )
    assert config.branches.enabled is False
    assert config.branches.max_branches == 2


def test_branches_config_parses_overrides(tmp_path: Path) -> None:
    config = RCConfig.from_dict(
        _base_config(
            tmp_path,
            {
                "enabled": True,
                "max_branches": 3,
                "budget_usd": 1.5,
                "manual_branch": "b2",
                "metric_weight": 0.5,
                "quality_weight": 0.3,
                "cost_weight": 0.2,
            },
        ),
        project_root=tmp_path,
        check_paths=False,
    )
    assert config.branches.enabled is True
    assert config.branches.max_branches == 3
    assert config.branches.budget_usd == pytest.approx(1.5)
    assert config.branches.manual_branch == "b2"
