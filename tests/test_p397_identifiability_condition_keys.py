"""P-397: Stage 10 identifiability condition-key normalization and plan_ref mapping.

Covers S-1 (deterministic canonical keys in identifiability_issues) and S-2
(explicit blueprint ``conditions[].plan_ref`` alias mapping + prompt contract),
including independent rollback switches and the C-19 fixture.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from researchclaw.pipeline import identifiability as ident

ROOT = Path(__file__).resolve().parents[1]

C19_PLAN_CONDITIONS = [
    "CUSUM",
    "EWMA",
    "tau-KL coarse screening",
    "Frechet adjoint state changepoint detector",
    "hierarchical drift monitor",
    "remove tau-KL coarse screening",
    "remove Frechet adjoint state detector",
    "use Euclidean embedding instead of Frechet",
]


def _design(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "controls": {
            "positive": {"condition_ref": "tau_kl_coarse_screening"},
            "negative": {"condition_ref": "remove_tau_kl_coarse_screening"},
        },
        "baselines": [{"condition_ref": "cusum"}, {"condition_ref": "ewma"}],
        "ground_truth": {"definition": "annotated changepoints"},
        "metric_definition": {"name": "precision", "detection_target": "onset"},
    }
    base.update(overrides)
    return base


def _codes(design: dict[str, Any], conditions: list[str], **kwargs: Any) -> list[str]:
    issues = ident.identifiability_issues(
        design, None, conditions, **kwargs,
    )
    return sorted({issue.code for issue in issues})


class TestS1CanonicalConditionKeys:
    def test_canonical_condition_key_rules(self) -> None:
        assert ident.canonical_condition_key("CUSUM") == "cusum"
        assert ident.canonical_condition_key("EWMA") == "ewma"
        assert ident.canonical_condition_key("tau-KL coarse screening") == (
            "tau_kl_coarse_screening"
        )
        assert ident.canonical_condition_key("τ-KL coarse screening") == (
            "tau_kl_coarse_screening"
        )
        assert ident.canonical_condition_key("remove tau-KL coarse screening") == (
            "remove_tau_kl_coarse_screening"
        )
        assert ident.canonical_condition_key("---") == ""
        assert ident.canonical_condition_key(None) == ""

    def test_c19_fixture_four_issues_cleared_with_normalization(self) -> None:
        design = _design()
        assert _codes(design, C19_PLAN_CONDITIONS) == []

    def test_unmatched_ref_still_fail_closed(self) -> None:
        design = _design(
            baselines=[{"condition_ref": "missing_condition"}],
        )
        issues = ident.identifiability_issues(
            design, None, C19_PLAN_CONDITIONS,
        )
        assert [issue.code for issue in issues] == [ident.BASELINE_NOT_IN_PLAN]
        assert issues[0].subject == "missing_condition"
        assert "not one of the planned conditions" in issues[0].detail

    def test_normalization_switch_off_restores_c19_issues(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            ident, "IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED", False,
        )
        codes = _codes(_design(), C19_PLAN_CONDITIONS)
        assert codes == [
            ident.BASELINE_NOT_IN_PLAN, ident.CONTROL_NOT_IN_PLAN,
        ]
        issues = ident.identifiability_issues(
            _design(), None, C19_PLAN_CONDITIONS,
        )
        assert len(issues) == 4

    def test_empty_plan_conditions_still_skip_reference_checks(self) -> None:
        assert ident.identifiability_issues(_design(), None, []) == []

    def test_plan_conditions_raw_list_is_preserved(self) -> None:
        plan_yaml = (
            "baselines:\n  - CUSUM\n  - EWMA\n"
            "proposed_methods:\n  - tau-KL coarse screening\n"
            "ablations:\n  - remove tau-KL coarse screening\n"
        )
        raw = ident.plan_conditions(plan_yaml)
        assert raw == [
            "CUSUM", "EWMA", "tau-KL coarse screening",
            "remove tau-KL coarse screening",
        ]


class TestS2PlanRefMapping:
    @staticmethod
    def _semantic_blueprint(plan_ref: str) -> dict[str, Any]:
        return {
            "conditions": [
                {
                    "name": "euclidean_embedding_instead_of_frechet",
                    "plan_ref": plan_ref,
                    "class": "EuclideanMonitor",
                },
            ],
            "identifiability": {
                "controls": {
                    "positive": {"condition_ref": "CUSUM"},
                    "negative": {"condition_ref": "CUSUM"},
                },
                "baselines": [
                    {"condition_ref": "euclidean_embedding_instead_of_frechet"},
                ],
                "ground_truth": {"definition": "annotated changepoints"},
                "metric_definition": {"name": "precision", "detection_target": "onset"},
            },
        }

    def test_semantic_ablation_resolves_with_both_switches(self) -> None:
        plan = ["CUSUM", "use Euclidean embedding instead of Frechet"]
        result = ident.evaluate_blueprint(
            self._semantic_blueprint("use Euclidean embedding instead of Frechet"),
            {}, plan,
        )
        assert result["status"] == "pass"
        assert result["codes"] == []

    def test_semantic_ablation_requires_s2_alias_when_s1_enabled(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            ident, "IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED", False,
        )
        plan = ["CUSUM", "use Euclidean embedding instead of Frechet"]
        result = ident.evaluate_blueprint(
            self._semantic_blueprint("use Euclidean embedding instead of Frechet"),
            {}, plan,
        )
        assert result["status"] == "fail"
        assert ident.BASELINE_NOT_IN_PLAN in result["codes"]

    def test_s2_alias_works_with_s1_off_for_exact_names(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            ident, "IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED", False,
        )
        plan = ["CUSUM", "use Euclidean embedding instead of Frechet"]
        result = ident.evaluate_blueprint(
            self._semantic_blueprint("use Euclidean embedding instead of Frechet"),
            {}, plan,
        )
        assert result["status"] == "pass"

    def test_alias_target_missing_from_plan_is_fail_closed(self) -> None:
        plan = ["CUSUM"]
        result = ident.evaluate_blueprint(
            self._semantic_blueprint("condition not in plan"),
            {}, plan,
        )
        assert result["status"] == "fail"
        assert ident.BASELINE_NOT_IN_PLAN in result["codes"]

    def test_missing_or_malformed_plan_ref_falls_back_cleanly(self) -> None:
        blueprint = {
            "conditions": [
                "not-a-mapping",
                {"name": "cusum"},
                {"name": "tau_kl_coarse_screening", "plan_ref": ""},
            ],
            "identifiability": {
                "controls": {
                    "positive": {"condition_ref": "tau_kl_coarse_screening"},
                    "negative": {"condition_ref": "CUSUM"},
                },
                "baselines": [{"condition_ref": "cusum"}],
                "ground_truth": {"definition": "annotated changepoints"},
                "metric_definition": {"name": "precision", "detection_target": "onset"},
            },
        }
        assert ident.blueprint_condition_aliases(blueprint) == {}
        result = ident.evaluate_blueprint(
            blueprint, {}, ["CUSUM", "tau-KL coarse screening"],
        )
        assert result["status"] == "pass"

    def test_s2_switch_off_ignores_aliases_even_when_passed(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            ident, "IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED", False,
        )
        plan = ["CUSUM", "use Euclidean embedding instead of Frechet"]
        design = self._semantic_blueprint("unused")["identifiability"]
        issues = ident.identifiability_issues(
            design, None, plan,
            condition_aliases={
                "euclidean_embedding_instead_of_frechet": (
                    "use Euclidean embedding instead of Frechet"
                ),
            },
        )
        assert [issue.code for issue in issues] == [ident.BASELINE_NOT_IN_PLAN]

    def test_both_switches_off_reproduce_c19_and_report_schema(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
    ) -> None:
        monkeypatch.setattr(
            ident, "IDENTIFIABILITY_CONDITION_KEY_NORMALIZATION_ENABLED", False,
        )
        monkeypatch.setattr(
            ident, "IDENTIFIABILITY_PLAN_REF_MAPPING_ENABLED", False,
        )
        issues = ident.identifiability_issues(
            _design(), None, C19_PLAN_CONDITIONS,
        )
        assert len(issues) == 4
        path = ident.write_identifiability_report(
            tmp_path, ident.evaluate_blueprint({"files": []}, {}),
        )
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert set(payload) == {
            "status", "codes", "issue_count", "counts", "issues",
            "tolerance_ratio_threshold", "at",
        }

    def test_blueprint_prompt_requires_plan_ref_and_shows_pairing(self) -> None:
        source = (ROOT / "researchclaw" / "prompts" / "shared.py").read_text(
            encoding="utf-8",
        )
        assert "plan_ref" in source
        assert "ExactPlanConditionName" in source
        assert "copied verbatim" in source
