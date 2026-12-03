"""Contract and gate registries (P-284).

D-284-1..5: one blueprint-derived contract source, one stage-gate registry,
the required deterministic order, and a migration that registers existing
gates without changing behaviour.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from researchclaw.pipeline import gate_registry
from researchclaw.pipeline.codegen_evidence import (
    _declared_signatures,
    _declared_symbols,
    check_entrypoint_calls,
    signature_mismatches,
)
from researchclaw.pipeline.contract_registry import (
    DATA_ENTRY_PREFIXES,
    DATA_ENTRY_SUFFIX,
    TRAIN_ENTRY_NAMES,
    build_contract_registry,
)
from researchclaw.pipeline.integration_probe import (
    PROBE_SCRIPT,
    _ENTRY_DATA_PREFIXES,
    _ENTRY_DATA_SUFFIX,
)
from researchclaw.pipeline.stage10_gates import GATE_REPORT, record_gate


BLUEPRINT = {
    "files": [
        {
            "name": "data.py",
            "generation_order": 1,
            "purpose": "dataset loading",
            "functions": [
                {
                    "name": "get_dataset",
                    "signature": "(config) -> dict",
                    "returns": "dict with X and y_next",
                },
            ],
        },
        {
            "name": "models.py",
            "generation_order": 2,
            "functions": [
                {
                    "name": "train_model",
                    "signature": "(config, dataset) -> tuple",
                },
            ],
        },
        {
            "name": "main.py",
            "generation_order": 3,
            "symbols": ["main"],
        },
        {
            # No generation_order: the symbol gate must ignore it, while the
            # signature gate keeps its historical "all named files" scope.
            "name": "helpers.py",
            "functions": [
                {"name": "assist", "signature": "(x) -> int"},
            ],
        },
    ],
}


class TestContractRegistry:
    def test_roles_arity_and_return_shape(self) -> None:
        registry = build_contract_registry(BLUEPRINT)

        dataset = registry.for_file("data.py")[0]
        train = registry.for_file("models.py")[0]
        assert dataset.role == "data"
        assert dataset.signature.arity == (1, 1)
        assert dataset.return_shape == "dict with X and y_next"
        assert train.role == "train"
        assert train.signature.arity == (2, 2)
        assert train.signature.returns == "tuple"
        assert registry.data_entries[0].name == "get_dataset"
        assert registry.train_entries[0].name == "train_model"

    def test_symbol_gate_ignores_unordered_files(self) -> None:
        # Migration contract: exactly the pre-P-284 symbol scope.
        assert _declared_symbols(BLUEPRINT) == [
            ("data.py", "get_dataset"),
            ("models.py", "train_model"),
            ("main.py", "main"),
        ]

    def test_signature_gate_keeps_named_files(self) -> None:
        assert _declared_signatures(BLUEPRINT) == [
            ("data.py", "get_dataset", "(config) -> dict"),
            ("models.py", "train_model", "(config, dataset) -> tuple"),
            ("helpers.py", "assist", "(x) -> int"),
        ]

    def test_static_checks_read_the_registry(self) -> None:
        registry = build_contract_registry(BLUEPRINT)
        assert signature_mismatches(
            BLUEPRINT,
            "models.py",
            "def train_model(config):\n    return None\n",
        )
        assert check_entrypoint_calls(
            BLUEPRINT,
            {"main.py": "from models import train_model\n"
                        "train_model(config, dataset, extra)\n"},
        )

    def test_string_symbols_keep_the_legacy_name_only_contract(self) -> None:
        blueprint = {
            "files": [{
                "name": "config.py",
                "generation_order": 1,
                "symbols": ["Config"],
            }],
        }
        registry = build_contract_registry(blueprint)
        symbol = registry.for_file("config.py")[0]
        assert symbol.signature is None
        assert registry.declared_signature_triples() == ()


class TestGateRegistry:
    def test_declares_the_required_contract_order(self) -> None:
        assert gate_registry.contract_order() == (
            "smoke", "entrypoint", "evidence", "probe",
        )
        gate_registry.assert_order(
            ["smoke", "entrypoint", "evidence", "probe"],
        )
        with pytest.raises(AssertionError):
            gate_registry.assert_order(["probe", "evidence"])

    def test_every_stage_gate_is_registered(self) -> None:
        used = {
            "alignment", "smoke", "metric_scan", "entry_contract",
            "probe", "entrypoint", "evidence", "grant",
            "metric_quality", "metric_contract",
        }
        for gate_id in used:
            assert gate_registry.require(gate_id).gate_id == gate_id
        with pytest.raises(KeyError):
            gate_registry.require("not_a_gate")

    def test_registry_entries_carry_the_required_fields(self) -> None:
        payload = gate_registry.as_list()
        assert payload
        for item in payload:
            assert set(item) == {
                "gate_id", "order", "severity", "exit_class", "shadow",
                "owner",
            }

    def test_record_gate_rejects_an_unregistered_gate(
        self, tmp_path: Path,
    ) -> None:
        with pytest.raises(KeyError):
            record_gate(tmp_path, "not_a_gate", "pass")
        assert not (tmp_path / GATE_REPORT).exists()

    def test_known_gate_records_unchanged(self, tmp_path: Path) -> None:
        record_gate(tmp_path, "probe", "pass")
        payload = json.loads((tmp_path / GATE_REPORT).read_text("utf-8"))
        assert payload["gates"][0]["gate"] == "probe"


class TestProbeConsumesRegistry:
    def test_probe_script_whitelists_come_from_the_registry(self) -> None:
        assert PROBE_SCRIPT.startswith("# P-284")
        assert f"DATA_PREFIXES = {tuple(DATA_ENTRY_PREFIXES)!r}" in PROBE_SCRIPT
        assert f"DATA_SUFFIX = {DATA_ENTRY_SUFFIX!r}" in PROBE_SCRIPT
        assert f"TRAIN_NAMES = {tuple(TRAIN_ENTRY_NAMES)!r}" in PROBE_SCRIPT
        assert _ENTRY_DATA_PREFIXES == DATA_ENTRY_PREFIXES
        assert _ENTRY_DATA_SUFFIX == DATA_ENTRY_SUFFIX
