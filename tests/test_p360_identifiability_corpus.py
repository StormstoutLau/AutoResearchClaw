"""P-360 (B-42 G-E): identifiability corpus structure and self-check."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import identifiability_corpus_check as icc  # noqa: E402


def _payload() -> dict:
    return json.loads(icc.CORPUS.read_text(encoding="utf-8"))


def test_corpus_passes_its_own_check() -> None:
    assert icc.check(_payload()) == []


def test_corpus_matches_findings_spec_counts() -> None:
    """findings §12.2: 16 cases = 11 positive + 4 negative + 1 clean."""
    cases = _payload()["cases"]
    positives = [c for c in cases if c["polarity"] == "positive"]
    negatives = [c for c in cases if c["polarity"] == "negative"]
    assert len(cases) == 16
    assert len(positives) == 11
    assert len(negatives) == 5          # 4 族负例 + 1 clean
    assert sum(1 for c in cases if c["family"] == "clean") == 1


def test_corpus_declares_every_family_code() -> None:
    payload = _payload()
    vocab = set(payload["code_vocabulary"])
    for family, spec in payload["families"].items():
        code = spec.get("code")
        if code:
            assert code in vocab, f"{family} 的码未在 vocabulary 中"


def test_missing_field_is_reported() -> None:
    payload = _payload()
    payload["cases"][0].pop("design")
    assert any("[C-6]" in item for item in icc.check(payload))


def test_positive_case_without_codes_is_reported() -> None:
    payload = _payload()
    target = next(c for c in payload["cases"] if c["polarity"] == "positive")
    target["expected_codes"] = []
    assert any("[C-5]" in item for item in icc.check(payload))


def test_negative_case_with_codes_is_reported() -> None:
    payload = _payload()
    target = next(c for c in payload["cases"] if c["polarity"] == "negative")
    target["expected_codes"] = ["identifiability_control_missing"]
    assert any("[C-5]" in item for item in icc.check(payload))


def test_unknown_code_is_reported() -> None:
    payload = _payload()
    payload["cases"][0]["expected_codes"] = ["identifiability_made_up"]
    assert any("[C-4]" in item for item in icc.check(payload))


def test_count_drift_is_reported() -> None:
    payload = copy.deepcopy(_payload())
    payload["cases"].pop()
    assert any("[C-2]" in item for item in icc.check(payload))


def test_family_polarity_drift_is_reported() -> None:
    payload = _payload()
    target = next(c for c in payload["cases"] if c["family"] == "control-missing"
                  and c["polarity"] == "negative")
    target["polarity"] = "positive"
    assert any("[C-3]" in item for item in icc.check(payload))
