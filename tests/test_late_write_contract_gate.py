"""P-299: a late write must not break the data-entry return contract.

B station g7-baseline-p296 (2026-12-06): the probe repair rewrote ``data.py``
and made ``get_dataset`` return a local dataclass again; the static check only
ran inside ``validate_code`` at generation time, so the next probe failed at
``dataset_shape`` after 2.5 hours.
"""
from __future__ import annotations

from researchclaw.pipeline.stage_impls import _code_generation as cg


DATACLASS_DATA = '''from dataclasses import dataclass


@dataclass
class YahooFinanceRegimeDataset:
    X: object
    y_next: object


def get_dataset(config):
    return YahooFinanceRegimeDataset(X=None, y_next=None)
'''

DICT_DATA = '''def get_dataset(config):
    return {"X": [], "y_next": []}
'''


class TestDataEntryReturnIssues:
    def test_dataclass_return_is_reported(self) -> None:
        issues = cg._data_entry_return_issues({"data.py": DATACLASS_DATA})
        assert issues
        assert "data.py" in issues[0]
        assert "get_dataset" in issues[0]

    def test_dict_return_is_clean(self) -> None:
        assert cg._data_entry_return_issues({"data.py": DICT_DATA}) == []


class TestMergeGate:
    def test_merge_rejects_data_entry_regression(self) -> None:
        original = {"data.py": DICT_DATA}
        merged = cg._merge_repair_files(original, {"data.py": DATACLASS_DATA})
        assert merged == original

    def test_merge_accepts_data_entry_fix(self) -> None:
        original = {"data.py": DATACLASS_DATA}
        merged = cg._merge_repair_files(original, {"data.py": DICT_DATA})
        assert merged["data.py"] == DICT_DATA


class TestCandidateGate:
    def test_new_contract_issues_reports_data_entry(self) -> None:
        problems = cg._new_contract_issues(
            {"data.py": DICT_DATA}, {"data.py": DATACLASS_DATA}, None,
        )
        assert any(problem.startswith("[data_entry]") for problem in problems)
