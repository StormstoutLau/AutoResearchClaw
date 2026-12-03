"""Stage 10 blueprint signature contract (P-279).

The b19 field run failed at the probe because the blueprint declared
``train_model(config, dataset)`` while the generated module implemented
``train_model(model, X_train, y_train, config)`` and ``main.py`` called it with
three arguments.  These tests pin the static checks that catch that drift
before the probe runs.
"""

from __future__ import annotations

import ast

from researchclaw.pipeline.codegen_evidence import (
    check_entrypoint_calls,
    check_symbol_contract,
    ensure_train_entry_contract,
    file_contract_violations,
    signature_mismatches,
)


def _blueprint(signature: str = "(config, dataset) -> tuple", name: str = "train_model"):
    return {
        "files": [
            {
                "name": "models.py",
                "generation_order": 1,
                "functions": [{"name": name, "signature": signature}],
            },
            {
                "name": "main.py",
                "generation_order": 2,
            },
        ],
    }


def _models(signature: str) -> str:
    return f"""
class Model:
    def forward(self, x):
        return x


def train_model{signature}:
    return Model(), {{}}
"""


def test_correct_train_signature_passes() -> None:
    assert signature_mismatches(_blueprint(), "models.py", _models("(config, dataset)")) == []


def test_aliases_pass() -> None:
    assert signature_mismatches(_blueprint(), "models.py", _models("(cfg, ds)")) == []


def test_optional_parameter_passes() -> None:
    assert signature_mismatches(
        _blueprint(), "models.py", _models("(config, dataset, seed=0)"),
    ) == []


def test_varargs_pass() -> None:
    assert signature_mismatches(
        _blueprint(), "models.py", _models("(config, dataset, *args, **kwargs)"),
    ) == []


def test_wrong_train_signature_is_flagged() -> None:
    issues = signature_mismatches(
        _blueprint(), "models.py", _models("(model, X_train, y_train, config)"),
    )

    assert len(issues) == 1
    assert "train_model" in issues[0]
    assert "(model, X_train, y_train, config)" in issues[0]


def test_too_few_parameters_are_flagged() -> None:
    issues = signature_mismatches(_blueprint(), "models.py", _models("(config)"))

    assert len(issues) == 1
    assert "accepts 1 positional" in issues[0]


def test_main_call_with_three_arguments_is_flagged() -> None:
    main = "def main():\n    train_model(model, dataset, cfg)\n"
    failures = check_entrypoint_calls(_blueprint(), {"main.py": main})

    assert [failure.code for failure in failures] == ["entrypoint_call_mismatch"]
    assert "passes 3" in failures[0].detail


def test_main_call_with_two_arguments_passes() -> None:
    main = "def main():\n    train_model(cfg, ds)\n"
    assert check_entrypoint_calls(_blueprint(), {"main.py": main}) == []


def test_main_keyword_call_passes() -> None:
    main = "def main():\n    train_model(config=cfg, dataset=ds)\n"
    assert check_entrypoint_calls(_blueprint(), {"main.py": main}) == []


def test_file_contract_violations_combines_missing_and_signature() -> None:
    blueprint = {
        "files": [
            {
                "name": "models.py",
                "generation_order": 1,
                "functions": [
                    {"name": "train_model", "signature": "(config, dataset) -> tuple"},
                    {"name": "helper"},
                ],
            },
        ],
    }
    issues = file_contract_violations(
        blueprint,
        "models.py",
        _models("(model, X_train, y_train, config)"),
    )

    assert any("missing symbol helper" in issue for issue in issues)
    assert any("train_model signature" in issue for issue in issues)


def test_check_symbol_contract_reports_signature_mismatch() -> None:
    failures = check_symbol_contract(
        _blueprint(), {"models.py": _models("(model, X_train, y_train, config)")},
    )

    assert [failure.code for failure in failures] == ["blueprint_signature_mismatch"]
    assert "models.py:train_model" in failures[0].detail


def test_check_symbol_contract_reports_call_mismatch() -> None:
    failures = check_symbol_contract(
        _blueprint(),
        {
            "models.py": _models("(config, dataset)"),
            "main.py": "def main():\n    train_model(model, dataset, cfg)\n",
        },
    )

    assert [failure.code for failure in failures] == ["entrypoint_call_mismatch"]
    assert "main.py:train_model" in failures[0].detail


def test_ensure_train_entry_contract_normalizes_bad_signature() -> None:
    blueprint = _blueprint(signature="(model, dataset, config) -> tuple")

    assert ensure_train_entry_contract(blueprint) is True
    function = blueprint["files"][0]["functions"][0]
    assert function["signature"] == "(config, dataset) -> tuple"
    assert "Signature contract" in function["pseudocode"]


def test_ensure_train_entry_contract_leaves_correct_signature_alone() -> None:
    blueprint = _blueprint()

    assert ensure_train_entry_contract(blueprint) is False
    assert blueprint["files"][0]["functions"][0]["signature"] == (
        "(config, dataset) -> tuple"
    )


def test_signature_parser_handles_annotations_and_defaults() -> None:
    code = "def helper(a: int, b: dict[str, int] = {}, *args, **kwargs):\n    pass\n"
    blueprint = {
        "files": [{
            "name": "helpers.py",
            "generation_order": 1,
            "functions": [{
                "name": "helper",
                "signature": "helper(a: int, b: dict = None) -> None",
            }],
        }],
    }

    assert signature_mismatches(blueprint, "helpers.py", code) == []
    assert isinstance(ast.parse(code), ast.Module)
