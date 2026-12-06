"""Tests for P-250 probe layers (W4)."""

from __future__ import annotations

from pathlib import Path

from researchclaw.pipeline import integration_probe as ip


class TestClassifyFailure:
    def test_v1_is_always_hard(self) -> None:
        assert ip._classify_failure("data_entry", "boom", "v1") == (
            "hard_fail", "data_entry",
        )

    def test_optional_dependency_is_soft(self) -> None:
        layer, code = ip._classify_failure(
            "import_modules",
            "ModuleNotFoundError: No module named 'xgboost'",
            "v2",
        )
        assert (layer, code) == ("soft_warn", "optional_dep_missing")

    def test_non_optional_import_is_hard(self) -> None:
        layer, code = ip._classify_failure(
            "import_modules",
            "ModuleNotFoundError: No module named 'my_project'",
            "v2",
        )
        assert (layer, code) == ("hard_fail", "import_failed")

    def test_monitor_constant_is_soft_first(self) -> None:
        layer, code = ip._classify_failure(
            "monitor:M", "AssertionError: M.score() is constant (std=0)", "v2",
        )
        assert (layer, code) == ("soft_warn", "monitor_constant_first")

    def test_monitor_semantic_mismatch_is_unknown(self) -> None:
        layer, code = ip._classify_failure(
            "monitor:M", "KeyError: 'window'", "v2",
        )
        assert (layer, code) == ("unknown", "monitor_input_mismatch")

    def test_monitor_runtime_error_is_hard(self) -> None:
        layer, code = ip._classify_failure(
            "monitor:M", "RuntimeError: boom", "v2",
        )
        assert (layer, code) == ("hard_fail", "monitor_failed")

    def test_data_and_train_failures_are_hard(self) -> None:
        for step in ("data_entry", "dataset_none", "dataset_shape", "train"):
            assert ip._classify_failure(step, "boom", "v2")[0] == "hard_fail"


class TestConstantRetry:
    """P-250 review fix (B-8): the constant window lives inside one probe
    run (same monitor sampled twice), not across probe re-runs."""

    def _constant(self) -> ip.ProbeResult:
        return ip.ProbeResult(
            ok=False,
            failed_step="monitor:M",
            error="M.score() is constant (std=0)",
            layer="soft_warn",
            code="monitor_constant_first",
        )

    def test_repeat_sample_is_hard(self) -> None:
        layer, code = ip._classify_failure(
            "monitor:M",
            "AssertionError: M.score() is constant (std=0) on repeat sample",
            "v2",
        )
        assert (layer, code) == ("hard_fail", "monitor_constant_2")

    def test_first_constant_is_soft(self) -> None:
        layer, code = ip._classify_failure(
            "monitor:M", "AssertionError: M.score() is constant (std=0)", "v2",
        )
        assert (layer, code) == ("soft_warn", "monitor_constant_first")


    def test_builder_mismatch_is_unknown(self) -> None:
        layer, code = ip._classify_failure(
            "monitor:M",
            "AssertionError: builder monitor inputs mismatch: TypeError: bad",
            "v2",
        )
        assert (layer, code) == ("unknown", "monitor_input_mismatch")

    def test_v2_constant_does_not_rerun_probe(self, monkeypatch) -> None:
        calls: list[int] = []

        def fake(exp_dir, **kwargs):
            calls.append(1)
            return self._constant()

        monkeypatch.setattr(ip, "_run_probe_once", fake)
        result = ip.run_probe(Path("exp"), layers="v2")
        assert result.layer == "soft_warn"
        assert len(calls) == 1

    def test_v1_does_not_retry_constant(self, monkeypatch) -> None:
        calls: list[int] = []

        def fake(exp_dir, **kwargs):
            calls.append(1)
            return ip.ProbeResult(
                ok=False, failed_step="monitor:M",
                error="M.score() is constant (std=0)",
                layer="hard_fail", code="monitor:M",
            )

        monkeypatch.setattr(ip, "_run_probe_once", fake)
        result = ip.run_probe(Path("exp"), layers="v1")
        assert result.layer == "hard_fail"
        assert len(calls) == 1


class TestProbeRepairRoundsBudget:
    """P-298: a third target can surface after two successful repairs."""

    def _probe(self) -> ip.ProbeResult:
        return ip.ProbeResult(
            ok=False,
            failed_step="monitor:M",
            error="M.score() is constant (std=0)",
            layer="hard_fail",
            files=["methods_base.py"],
        )

    def test_third_round_is_allowed(self) -> None:
        from researchclaw.pipeline.stage_impls import _code_generation as cg

        assert cg.PROBE_REPAIR_ROUNDS == 3
        target = cg._next_probe_repair_round(
            2, self._probe(), {"methods_base.py": ""}, object(),
        )
        assert target == ["methods_base.py"]

    def test_budget_still_is_bounded(self) -> None:
        from researchclaw.pipeline.stage_impls import _code_generation as cg

        target = cg._next_probe_repair_round(
            3, self._probe(), {"methods_base.py": ""}, object(),
        )
        assert target == []


def test_probe_report_includes_layer_and_code(tmp_path: Path) -> None:
    result = ip.ProbeResult(
        ok=False, failed_step="monitor:M", error="constant",
        layer="soft_warn", code="monitor_constant_first",
    )
    path = ip.write_probe_report(tmp_path, result)
    text = path.read_text(encoding="utf-8")
    assert '"layer": "soft_warn"' in text
    assert '"code": "monitor_constant_first"' in text
