"""P-375: a still-truncated Stage 10 repair reply must not be merged."""

from __future__ import annotations

from types import SimpleNamespace

from researchclaw.pipeline.stage_impls import _code_generation as cg

# Complete main.py + config.py followed by a fragment whose cut lands on a
# parseable expression line (p374 onsite: methods.py ended with ``self.use_fre``).
_PARTIAL_REPLY = (
    "```filename:main.py\n"
    "def main():\n"
    "    print('METRIC_DEF: precision | direction=higher | desc=ok')\n"
    "    print('precision: 1.0')\n"
    "\n"
    "if __name__ == '__main__':\n"
    "    main()\n"
    "```\n"
    "```filename:config.py\n"
    "STEPS = 10\n"
    "```\n"
    "```filename:methods.py\n"
    "class Base:\n"
    "    def __init__(self):\n"
    "        self.use_fre\n"
)


def _resp(*, truncated: bool = False, finish_reason: str = "stop"):
    return SimpleNamespace(truncated=truncated, finish_reason=finish_reason)


def test_parseable_fragment_passes_raw_extractor() -> None:
    """Without the truncation flag the cut file parses and would overwrite."""
    accepted = cg._extract_valid_repair_files(
        _PARTIAL_REPLY, {"config.py", "methods.py", "main.py"},
    )
    assert set(accepted) == {"config.py", "methods.py", "main.py"}
    assert accepted["methods.py"].rstrip().endswith("self.use_fre")


def test_truncated_reply_is_rejected_whole() -> None:
    accepted = cg._extract_mergeable_repair_files(
        _PARTIAL_REPLY, {"config.py", "methods.py", "main.py"},
        _resp(truncated=True),
    )
    assert accepted == {}


def test_finish_reason_length_is_treated_as_truncated() -> None:
    accepted = cg._extract_mergeable_repair_files(
        _PARTIAL_REPLY, {"config.py", "methods.py", "main.py"},
        _resp(finish_reason="length"),
    )
    assert accepted == {}


def test_complete_reply_still_merges() -> None:
    accepted = cg._extract_mergeable_repair_files(
        _PARTIAL_REPLY, {"config.py", "methods.py", "main.py"}, _resp(),
    )
    assert set(accepted) == {"config.py", "methods.py", "main.py"}


def test_repair_merge_sites_use_the_truncation_guard() -> None:
    """Both whole-project merge sites route through the guarded extractor."""
    import inspect

    source = inspect.getsource(cg._execute_code_generation_impl)
    assert source.count("_extract_mergeable_repair_files(") >= 2
