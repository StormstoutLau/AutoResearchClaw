"""P-346: recover a module whose declared constants were inlined as literals.

p345's segmented blueprint declared ``EPS``/``ADJ_SCALE``/``FRECHET_EPS`` and
used them only as default values.  The model emitted the literals instead, the
whole-file repair repeated that choice, and the symbol-only merge was
all-or-nothing, so Stage 10 aborted after 34 minutes.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline.code_agent import CodeAgent
from researchclaw.pipeline.codegen_evidence import (
    missing_symbols,
    synthesize_constant_defaults,
)

BLUEPRINT = {
    "files": [
        {
            "name": "methods.py",
            "generation_order": 5,
            "dependencies": ["config.py", "models.py"],
            "functions": [
                {
                    "name": "compute_tau_kl",
                    "signature": (
                        "compute_tau_kl(p, q, tau: float = TAU_DEFAULT, "
                        "eps: float = EPS, clip: float = KL_CLIP) -> float"
                    ),
                },
                {
                    "name": "compute_frechet_adjoint",
                    "signature": (
                        "compute_frechet_adjoint(J, v, scale: float = ADJ_SCALE, "
                        "eps: float = FRECHET_EPS) -> float"
                    ),
                },
            ],
            "required_symbols": [
                "EPS",
                "TAU_DEFAULT",
                "KL_CLIP",
                "ADJ_SCALE",
                "FRECHET_EPS",
            ],
        }
    ]
}

INLINED_CODE = (
    "import numpy as np\n"
    "\n"
    "def compute_tau_kl(p, q, tau: float = 1.0, eps: float = 1e-12, "
    "clip: float = 10.0) -> float:\n"
    "    return 0.0\n"
    "\n"
    "def compute_frechet_adjoint(J, v, scale: float = 0.5, "
    "eps: float = 1e-12) -> float:\n"
    "    return 0.0\n"
)


class _FakePM:
    def sub_prompt(self, name, **kwargs):  # noqa: ANN001
        return SimpleNamespace(system="sys", user="user", version="test")

    def for_stage(self, *args, **kwargs):  # noqa: ANN002, ANN003
        return SimpleNamespace(system="sys", user="user", version="test")

    def system(self, name):  # noqa: ANN001
        return "sys"


def _agent(tmp_path: Path) -> CodeAgent:
    return CodeAgent(
        llm=None,
        prompts=_FakePM(),
        config=CodeAgentConfig(
            review_max_rounds=0, hard_validation=False, exec_fix_max_iterations=0,
        ),
        stage_dir=tmp_path,
    )


def _resp(content: str) -> SimpleNamespace:
    return SimpleNamespace(
        content=content, truncated=False, finish_reason="stop", model="fake",
    )


def test_missing_symbols_sees_module_level_constants():
    code = "EPS = 1e-12\nTAU_DEFAULT = 1.0\n"

    missing = missing_symbols(BLUEPRINT, "methods.py", code)

    assert "EPS" not in missing
    assert "TAU_DEFAULT" not in missing
    assert {"KL_CLIP", "ADJ_SCALE", "FRECHET_EPS"} <= set(missing)


def test_local_constant_does_not_satisfy_module_contract():
    code = "def f():\n    EPS = 1e-12\n    return EPS\n"

    assert "EPS" in missing_symbols(BLUEPRINT, "methods.py", code)


def test_p345_contract_is_missing_before_synthesis():
    missing = missing_symbols(BLUEPRINT, "methods.py", INLINED_CODE)

    assert set(missing) == {"EPS", "TAU_DEFAULT", "KL_CLIP", "ADJ_SCALE", "FRECHET_EPS"}


def test_synthesis_restores_constants_from_signature_defaults():
    fixed, synthesized = synthesize_constant_defaults(
        BLUEPRINT,
        "methods.py",
        INLINED_CODE,
        missing_symbols(BLUEPRINT, "methods.py", INLINED_CODE),
    )

    assert set(synthesized) == {"EPS", "TAU_DEFAULT", "KL_CLIP", "ADJ_SCALE", "FRECHET_EPS"}
    assert "TAU_DEFAULT = 1.0" in fixed
    assert "EPS = 1e-12" in fixed
    assert "KL_CLIP = 10.0" in fixed
    assert "ADJ_SCALE = 0.5" in fixed
    assert "FRECHET_EPS = 1e-12" in fixed
    assert missing_symbols(BLUEPRINT, "methods.py", fixed) == []


def test_synthesis_uses_blueprint_constant_values():
    blueprint = {
        "files": [
            {
                "name": "methods.py",
                "generation_order": 1,
                "functions": [
                    {
                        "name": "compute_tau_kl",
                        "signature": (
                            "compute_tau_kl(p, q, tau: float = TAU_DEFAULT, "
                            "eps: float = EPS, clip: float = KL_CLIP) -> float"
                        ),
                    }
                ],
                "required_symbols": [
                    {"name": "EPS", "type": "float", "value": 1e-12},
                    {"name": "TAU_DEFAULT", "type": "float", "value": 1.0},
                    {"name": "KL_CLIP", "type": "float", "value": 10.0},
                    {"name": "HIST_LEN", "type": "int", "value": 1024},
                    {"name": "ADJ_SCALE", "type": "float", "value": 1.0},
                    {"name": "FRECHET_EPS", "type": "float", "value": 1e-08},
                ],
            }
        ]
    }
    code = (
        "def compute_tau_kl(p, q, tau: float = 1.0, eps: float = 1e-12, "
        "clip: float = 10.0) -> float:\n"
        "    return 0.0\n"
    )

    fixed, synthesized = synthesize_constant_defaults(
        blueprint,
        "methods.py",
        code,
        ["EPS", "TAU_DEFAULT", "KL_CLIP", "HIST_LEN", "ADJ_SCALE", "FRECHET_EPS"],
    )

    assert "HIST_LEN = 1024" in fixed
    assert "ADJ_SCALE = 1.0" in fixed
    assert "FRECHET_EPS = 1e-08" in fixed
    assert missing_symbols(blueprint, "methods.py", fixed) == []


def test_synthesis_skips_constant_already_referenced_in_code():
    code = (
        "import numpy as np\n"
        "\n"
        "def compute_tau_kl(p, q, tau: float = 1.0, eps: float = 1e-12, "
        "clip: float = 10.0) -> float:\n"
        "    return EPS\n"
    )

    fixed, synthesized = synthesize_constant_defaults(
        BLUEPRINT, "methods.py", code, ["EPS", "TAU_DEFAULT", "KL_CLIP"],
    )

    assert "EPS" not in synthesized
    assert "EPS = " not in fixed
    assert "TAU_DEFAULT = 1.0" in fixed


def test_synthesis_skips_conflicting_defaults():
    blueprint = {
        "files": [
            {
                "name": "methods.py",
                "generation_order": 1,
                "functions": [
                    {
                        "name": "f",
                        "signature": "f(eps: float = EPS) -> float",
                    },
                    {
                        "name": "g",
                        "signature": "g(eps: float = EPS) -> float",
                    },
                ],
                "required_symbols": ["EPS"],
            }
        ]
    }
    code = (
        "def f(eps: float = 1e-12) -> float:\n"
        "    return 0.0\n"
        "def g(eps: float = 1e-9) -> float:\n"
        "    return 0.0\n"
    )

    fixed, synthesized = synthesize_constant_defaults(
        blueprint, "methods.py", code, ["EPS"],
    )

    assert synthesized == []
    assert fixed == code


def test_partial_merge_keeps_available_definitions():
    merged, missing = CodeAgent._merge_symbol_definitions(
        "X = 1\n", "Y = 2\n", ["Y", "Z"],
    )

    assert "Y = 2" in merged
    assert "X = 1" in merged
    assert missing == ["Z"]


def test_symbol_only_repair_uses_second_round_for_remaining_names(
    tmp_path: Path,
) -> None:
    agent = _agent(tmp_path)
    replies = iter([
        "```python\nA = 1\n```",
        "```python\nB = 2\n```",
    ])
    agent._chat = lambda *args, **kwargs: _resp(next(replies))  # type: ignore[assignment]

    merged = agent._symbol_only_repair(
        file_name="methods.py",
        base="X = 1\n",
        missing=["A", "B"],
        system="sys",
        budget=8192,
    )

    assert "A = 1" in merged
    assert "B = 2" in merged
    compile(merged, "methods.py", "exec")


def test_symbol_only_repair_returns_empty_when_nothing_merges(
    tmp_path: Path,
) -> None:
    agent = _agent(tmp_path)
    agent._chat = lambda *args, **kwargs: _resp(  # type: ignore[assignment]
        "```python\nUNRELATED = 1\n```"
    )

    assert agent._symbol_only_repair(
        file_name="methods.py",
        base="X = 1\n",
        missing=["Y"],
        system="sys",
        budget=8192,
    ) == ""
