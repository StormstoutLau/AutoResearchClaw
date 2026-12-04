"""P-272: tri-role review panel, rubric parsing and aggregation."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from researchclaw.pipeline.review_service import (
    ReviewerReport,
    aggregate_recommendation,
    parse_reviewer_report,
    render_panel_markdown,
    run_review_panel,
)


def _payload(
    *,
    recommendation: str = "minor_revision",
    soundness: float = 7.0,
    severity: str = "major",
) -> dict:
    return {
        "scores": {
            "soundness": soundness,
            "novelty": 6,
            "reproducibility": 8,
            "statistics": 5,
            "clarity": 7,
        },
        "overall": soundness,
        "recommendation": recommendation,
        "strengths": ["clear"],
        "weaknesses": ["small sample"],
        "issues": [{
            "id": "A-1",
            "severity": severity,
            "section": "Experiments",
            "problem": "No ablation",
            "required_action": "Add an ablation study",
        }],
    }


class _PanelLLM:
    def __init__(self, model: str, payload: dict | str) -> None:
        self.config = SimpleNamespace(primary_model=model)
        self.payload = payload
        self.calls = 0

    def chat(self, messages, *, system=None, json_mode=False, max_tokens=None,
             strip_thinking=False):
        self.calls += 1
        role = "A"
        match = re.search(r"Reviewer ([ABC])", system or "")
        if match:
            role = match.group(1)
        content = (
            self.payload if isinstance(self.payload, str)
            else json.dumps(self.payload)
        )
        return SimpleNamespace(content=content, model=self.config.primary_model)


def _three(payloads: list[dict | str]) -> list[_PanelLLM]:
    return [
        _PanelLLM(f"model-{index}", payload)
        for index, payload in enumerate(payloads)
    ]


class TestParsing:
    def test_valid_json_is_parsed(self) -> None:
        report = parse_reviewer_report(
            json.dumps(_payload()), reviewer_id="A", role="methodology",
            model="m1", author_model="author",
        )
        assert report.parse_error == ""
        assert report.scores["soundness"] == 7.0
        assert report.overall == 7.0
        assert report.recommendation == "minor_revision"
        assert report.independent is True
        assert report.issues[0].severity == "major"
        assert report.issues[0].required_action == "Add an ablation study"

    def test_invalid_json_degrades(self) -> None:
        report = parse_reviewer_report(
            "not json", reviewer_id="B", role="domain",
            model="m2", author_model="author",
        )
        assert report.parse_error == "invalid review JSON"
        assert report.scores == {}
        assert report.issues == ()

    def test_recommendation_aliases(self) -> None:
        assert aggregate_recommendation((
            ReviewerReport("A", "r", "m", True, recommendation="minor_revision"),
            ReviewerReport("B", "r", "m", True, recommendation="accept"),
        )) == "minor_revision"


class TestPanel:
    def test_three_reports_and_reject_wins(self) -> None:
        llms = _three([
            _payload(recommendation="accept"),
            _payload(recommendation="reject"),
            _payload(recommendation="major_revision"),
        ])

        panel = run_review_panel(
            "# Paper", config=None, llms=llms, author_model="author",
        )

        assert [report.reviewer_id for report in panel.reports] == ["A", "B", "C"]
        assert [report.calls for report in llms] == [1, 1, 1]
        assert panel.decision == "reject"
        assert panel.independent is True

    def test_major_beats_minor(self) -> None:
        llms = _three([
            _payload(recommendation="minor_revision"),
            _payload(recommendation="major_revision"),
            _payload(recommendation="accept"),
        ])
        panel = run_review_panel("# Paper", config=None, llms=llms)
        assert panel.decision == "major_revision"

    def test_invalid_reviewer_does_not_block_others(self) -> None:
        llms = _three([
            _payload(recommendation="minor_revision"),
            "garbage",
            _payload(recommendation="accept"),
        ])
        panel = run_review_panel("# Paper", config=None, llms=llms)

        assert panel.reports[1].parse_error == "invalid review JSON"
        assert panel.decision == "minor_revision"

    def test_no_llm_is_unknown_not_failure(self) -> None:
        panel = run_review_panel("# Paper", config=None, llms=[])
        assert panel.decision == "unknown"
        assert len(panel.reports) == 3
        assert all(report.parse_error for report in panel.reports)

    def test_markdown_is_stage19_compatible(self) -> None:
        panel = run_review_panel(
            "# Paper", config=None, llms=_three([_payload()]),
        )
        markdown = render_panel_markdown(panel)
        assert "# Reviews" in markdown
        assert "## Reviewer A — methodology" in markdown
        assert "decision:" in markdown
        assert "Required action: Add an ablation study" in markdown


class TestStageArtifacts:
    def test_peer_review_writes_panel_and_reviewer_files(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        import researchclaw.llm as llm_pkg

        panel = _three([_payload(), _payload(), _payload()])
        monkeypatch.setattr(llm_pkg, "build_panel_llms", lambda config: panel)
        monkeypatch.setattr(llm_pkg, "build_reviewer_llm", lambda config: None)

        from researchclaw.pipeline.stage_impls._review_publish import (
            _execute_peer_review,
        )

        run_dir = tmp_path
        (run_dir / "stage-17").mkdir(parents=True)
        (run_dir / "stage-17" / "paper_draft.md").write_text(
            "# Paper\nbody", encoding="utf-8",
        )
        stage_dir = run_dir / "stage-18"
        stage_dir.mkdir()
        author = _PanelLLM("gen-model", _payload())
        config = SimpleNamespace(
            llm=SimpleNamespace(provider="x", primary_model="gen-model"),
            research=SimpleNamespace(topic="t"),
        )

        result = _execute_peer_review(stage_dir, run_dir, config, object(), llm=author)

        assert result.status.name == "DONE"
        assert (stage_dir / "review_panel.json").is_file()
        for reviewer in ("A", "B", "C"):
            path = stage_dir / "reviews" / f"reviewer-{reviewer}.json"
            payload = json.loads(path.read_text("utf-8"))
            assert payload["reviewer_id"] == reviewer
        assert "review_panel.json" in result.artifacts
        provenance = json.loads(
            (stage_dir / "review_provenance.json").read_text("utf-8")
        )
        assert provenance["panel_decision"] == "minor_revision"
        assert provenance["panel_size"] == 3
