"""P-311: probe repair by replacing a single definition."""

from __future__ import annotations

from types import SimpleNamespace

from researchclaw.pipeline.stage_impls._code_generation import (
    _probe_symbols_for_target,
    _replace_symbol,
)

SOURCE = '''"""monitors."""


class KeepMe:
    def score(self):
        return [1.0, 2.0]


class OutputVolatilityMonitor:
    def score(self):
        return [0.0] * 16
'''


def test_replace_symbol_swaps_only_the_target_definition() -> None:
    replacement = (
        "class OutputVolatilityMonitor:\n"
        "    def score(self):\n"
        "        return [float(i) for i in range(16)]\n"
    )
    merged = _replace_symbol(SOURCE, "OutputVolatilityMonitor", replacement)
    assert merged is not None
    assert "class KeepMe" in merged
    assert "[0.0] * 16" not in merged
    assert "float(i) for i in range(16)" in merged
    compile(merged, "monitors.py", "exec")


def test_replace_symbol_rejects_unknown_or_mismatched_symbol() -> None:
    assert _replace_symbol(SOURCE, "Missing", "class Missing:\n    pass\n") is None
    assert _replace_symbol(SOURCE, "KeepMe", "class Other:\n    pass\n") is None
    assert _replace_symbol(SOURCE, "KeepMe", "def broken(:\n") is None


def test_probe_symbols_only_from_the_failing_target() -> None:
    probe = SimpleNamespace(
        files=["monitors.py", "data.py"],
        code="monitor:OutputVolatilityMonitor",
        target="monitors.py",
    )
    assert _probe_symbols_for_target(probe, "monitors.py") == [
        "OutputVolatilityMonitor",
    ]
    assert _probe_symbols_for_target(probe, "data.py") == []
    assert _probe_symbols_for_target(probe, "models.py") == []
