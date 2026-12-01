"""Tests for P-249 alignment A1/A2/A3 (W3)."""

from __future__ import annotations

from researchclaw.pipeline.stage10_alignment import (
    AlignmentReport,
    build_report,
    collect_evidence,
    decide,
    hard_checks,
    judge,
)


class _Resp:
    def __init__(self, content: str) -> None:
        self.content = content


class _FakeLLM:
    def __init__(self, content: str = "", *, fail: bool = False) -> None:
        self.content = content
        self.fail = fail
        self.calls = 0

    def chat(self, *_args, **_kwargs):
        self.calls += 1
        if self.fail:
            raise RuntimeError("transport down")
        return _Resp(self.content)


HEALTHY_FILES = {
    "main.py": '''
# batch normalization and generalization experiment
from pipeline import get_dataset, train_model
from monitor import Monitor

def run_one(condition):
    ds = get_dataset(config)
    model = train_model(config, ds)
    m = Monitor()
    m.fit_calibration(model, ds, None)
    print("condition=%s score: %s" % (condition, m.score(model, ds)))

def main():
    run_one(condition="baseline")
    run_one(condition="proposed")

if __name__ == "__main__":
    main()
''',
    "pipeline.py": '''
def get_dataset(config):
    return {"X": [[1.0], [2.0]], "y_next": [0.1, 0.2]}

def train_model(config, dataset):
    return {"model": "ok"}
''',
    "monitor.py": '''
class Monitor:
    def fit_calibration(self, model, ds, history=None):
        self.center = 0.0

    def score(self, model, ds, history=None):
        return [0.1, 0.9, 0.2]
''',
}

HEALTHY_BLUEPRINT = {
    "files": [
        {"name": "main.py", "generation_order": 1, "symbols": ["main"]},
        {
            "name": "pipeline.py", "generation_order": 2,
            "symbols": ["get_dataset", "train_model"],
        },
        {"name": "monitor.py", "generation_order": 3, "symbols": ["Monitor"]},
    ]
}

HEALTHY_PLAN = """
conditions:
  - name: baseline
  - name: proposed
"""

TOPIC = "Does batch normalization improve generalization in cnns?"


class TestHardChecks:
    def test_healthy_project_passes(self) -> None:
        assert hard_checks(
            TOPIC, HEALTHY_FILES, HEALTHY_BLUEPRINT, HEALTHY_PLAN,
        ) == []

    def test_missing_data_entry_is_reported(self) -> None:
        files = dict(HEALTHY_FILES)
        files["main.py"] = files["main.py"].replace(
            "from pipeline import get_dataset, train_model",
            "from pipeline import train_model",
        ).replace("ds = get_dataset(config)", "ds = None")
        files["pipeline.py"] = "def train_model(config, dataset):\n    return {}\n"
        codes = [f["code"] for f in hard_checks(
            TOPIC, files, HEALTHY_BLUEPRINT, HEALTHY_PLAN,
        )]
        assert "core_data_missing" in codes

    def test_missing_blueprint_symbol_is_reported(self) -> None:
        blueprint = {
            "files": [{
                "name": "pipeline.py", "generation_order": 2,
                "symbols": ["get_dataset", "train_model", "missing_helper"],
            }],
        }
        codes = [
            f["code"] for f in hard_checks(
                TOPIC, HEALTHY_FILES, blueprint, HEALTHY_PLAN,
            )
        ]
        assert "blueprint_symbol_missing" in codes

    def test_condition_count_low_is_reported(self) -> None:
        files = dict(HEALTHY_FILES)
        files["main.py"] = files["main.py"].replace(
            'run_one(condition="proposed")', "pass",
        )
        codes = [f["code"] for f in hard_checks(
            TOPIC, files, HEALTHY_BLUEPRINT, HEALTHY_PLAN,
        )]
        assert "condition_count_low" in codes

    def test_topic_terms_missing_is_reported(self) -> None:
        files = {"main.py": "def main():\n    return 1\n"}
        codes = [f["code"] for f in hard_checks(
            "quantum entanglement in topological insulators", files, {}, "",
        )]
        assert "topic_terms_missing" in codes


class TestEvidenceAndJudge:
    def test_evidence_includes_core_hook_bodies(self) -> None:
        evidence = collect_evidence(HEALTHY_FILES, HEALTHY_BLUEPRINT)
        assert "def get_dataset" in evidence
        assert '"y_next"' in evidence
        assert "core hook body" in evidence

    def test_judge_parse_failure_is_unknown(self) -> None:
        result = judge(TOPIC, "evidence", _FakeLLM("not json"))
        assert result["verdict"] == "unknown"
        assert result["parse_ok"] is False

    def test_judge_transport_failure_is_unknown(self) -> None:
        result = judge(TOPIC, "evidence", _FakeLLM(fail=True))
        assert result["verdict"] == "unknown"

    def test_judge_valid_misaligned(self) -> None:
        llm = _FakeLLM(
            '{"verdict": "misaligned", "scores": {"topic": 1}, '
            '"anchors": ["main.py"], "reason": "wrong method"}'
        )
        result = judge(TOPIC, "evidence", llm)
        assert result["verdict"] == "misaligned"
        assert result["anchors"] == ["main.py"]
        assert result["suggestions"] == ""

    def test_hard_failures_skip_llm(self) -> None:
        llm = _FakeLLM('{"verdict": "aligned"}')
        report = build_report(
            TOPIC, {"main.py": "def main():\n    return 1\n"}, {}, "", llm,
        )
        assert report.verdict == "misaligned"
        assert llm.calls == 0

    def test_unknown_never_becomes_misaligned(self) -> None:
        llm = _FakeLLM("garbage")
        report = build_report(TOPIC, HEALTHY_FILES, HEALTHY_BLUEPRINT,
                              HEALTHY_PLAN, llm)
        assert report.verdict == "unknown"
        assert decide(report, mode="hard") == "unknown"

    def test_independent_flag_is_carried(self) -> None:
        llm = _FakeLLM('{"verdict": "aligned", "reason": "ok"}')
        report = build_report(
            TOPIC, HEALTHY_FILES, HEALTHY_BLUEPRINT, HEALTHY_PLAN, llm,
            independent=True,
        )
        assert report.verdict == "aligned"
        assert report.independent is True
        assert report.evidence_digest.startswith("sha256:")


def test_alignment_report_round_trip() -> None:
    report = AlignmentReport(verdict="unknown", evidence_digest="sha256:x")
    assert report.to_dict()["verdict"] == "unknown"


class TestGateWiring:
    """P-250 review fixes (A-1/A-2): the Stage 10 gate block must keep the
    legacy rollback contract and never block on unknown."""

    def _gate_source(self) -> str:
        import inspect

        from researchclaw.pipeline.stage_impls import (
            _code_generation as module,
        )

        return inspect.getsource(module)

    def test_legacy_path_fails_with_unset_exit_class(self) -> None:
        source = self._gate_source()
        assert "_legacy_alignment" in source
        assert 'exit_class=None,' in source

    def test_hard_block_requires_misaligned(self) -> None:
        source = self._gate_source()
        assert '_alignment_verdict == "misaligned" and _alignment_judge_mode == "hard"' in source

    def test_unknown_only_warns(self) -> None:
        source = self._gate_source()
        assert 'alignment %s recorded as alignment_quality' in source

    def test_repair_only_for_misaligned(self) -> None:
        source = self._gate_source()
        assert 'alignment_report.verdict == "misaligned":' in source

    def test_gate_attempt_is_wired(self) -> None:
        source = self._gate_source()
        assert 'kwargs.setdefault("attempt", _gate_attempt)' in source
