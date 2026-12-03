"""Gate precision metrics and shadow policy (P-282)."""

from __future__ import annotations

from pathlib import Path

from researchclaw.gates import GateRule, effective_mode, precision_report
from researchclaw.replay import replay_corpus, replay_path

CORPUS = Path(__file__).resolve().parents[1] / "tools" / "gate_replay" / "corpus"

CLEAN_MAIN = '''\
def main():
    print("METRIC_DEF: primary_metric")


if __name__ == "__main__":
    main()
'''


def test_precision_report_counts_tp_fp_fn_tn() -> None:
    reports = [
        {"expected": {"gates": {"contract": False}}, "gates": {"contract": {"ok": False}}},
        {"expected": {"gates": {"contract": True}}, "gates": {"contract": {"ok": False}}},
        {"expected": {"gates": {"contract": True}}, "gates": {"contract": {"ok": True}}},
        {"expected": {"gates": {"contract": False}}, "gates": {"contract": {"ok": True}}},
    ]

    metrics = precision_report(reports)["contract"]

    assert (metrics["tp"], metrics["fp"], metrics["fn"], metrics["tn"]) == (1, 1, 1, 1)
    assert metrics["precision"] == 0.5
    assert metrics["mode"] == "warn"


def test_shadow_rule_never_blocks(tmp_path: Path) -> None:
    case = tmp_path / "case"
    (case / "files").mkdir(parents=True)
    (case / "architecture_spec.json").write_text('{"files": []}', encoding="utf-8")
    (case / "files" / "data.py").write_text(
        "def f(flag):\n    if flag:\n        x = 1\n    return x\n",
        encoding="utf-8",
    )
    (case / "files" / "main.py").write_text(CLEAN_MAIN, encoding="utf-8")

    report = replay_path(
        case, registry={"scoping": GateRule("scoping", shadow=True)},
    )

    assert report["gates"]["scoping"]["ok"] is False
    assert report["gates"]["scoping"]["mode"] == "shadow"
    assert report["policy_ok"] is True
    assert report["shadow"][0]["gate"] == "scoping"


def test_below_precision_threshold_becomes_warn() -> None:
    assert effective_mode("contract", precision=0.90) == "warn"
    assert effective_mode("contract", precision=0.99) == "critical"


def test_shadow_override_wins_over_precision() -> None:
    assert effective_mode(
        "scoping", precision=1.0, registry={"scoping": GateRule("scoping", shadow=True)},
    ) == "shadow"


def test_corpus_precision_report_is_complete() -> None:
    report = replay_corpus(CORPUS)

    assert report["matched"] is True
    assert report["precision"]["contract"]["precision"] == 1.0
    assert report["precision"]["contract"]["mode"] == "critical"
    assert report["precision"]["scoping"]["precision"] == 1.0
