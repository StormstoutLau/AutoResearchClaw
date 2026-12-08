"""P-338: exp_dir must be bound before the per-file M3 preflight.

B station run g7-baseline-p337 (2026-12-08) failed after 3416.7 s with
``UnboundLocalError: exp_dir`` at the per-file repair transaction.  The
assignment sat in the later "write experiment directory" block, after the
repair loop.  This guard keeps the binding above every ``exp_dir=exp_dir``
use in ``_execute_code_generation_impl``.
"""

from __future__ import annotations

import inspect

from researchclaw.pipeline.stage_impls import _code_generation


def test_exp_dir_is_bound_before_per_file_preflight() -> None:
    source = inspect.getsource(_code_generation._execute_code_generation_impl)
    lines = source.splitlines()
    assignments = [
        index for index, line in enumerate(lines)
        if line.strip() == 'exp_dir = stage_dir / "experiment"'
    ]
    uses = [
        index for index, line in enumerate(lines)
        if "exp_dir=exp_dir" in line
    ]

    assert assignments, "exp_dir assignment missing"
    assert uses, "per-file preflight use missing"
    assert min(assignments) < min(uses), (
        "exp_dir must be assigned before the per-file repair preflight; "
        "B station g7-baseline-p337 failed with UnboundLocalError"
    )
