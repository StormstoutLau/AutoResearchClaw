"""P-384（P-376 G-3 + G-4）：probe 候选事务化预验与修复回归识别。

覆盖范围：
* 纯函数：``probe_step_status`` / ``probe_failed_steps`` / ``step_regressions`` /
  ``step_fixes`` / ``alignment_hard_codes``；
* ``validate_probe_candidate``：修复且无回归 ⇒ accepted；引入回归 ⇒ regression
  且 ``exp_dir`` 原文件不变；失败集合未变 ⇒ no_progress；超时 ⇒ timeout；
  runner 异常 ⇒ probe_error；候选只写临时副本（不在 ``exp_dir`` 写候选）；
* 循环接线：``_preflight_probe_candidate`` 写 ``probe_candidate_preflight``
  repair_trace 行（candidate_digest / steps_before / steps_after / elapted /
  accept / rollback）；``_probe_issues_with_alignment`` 把对齐硬失败
  （如 ``core_monitor_missing``）带进 issue 文本；probe repair 循环按 verdict
  拒绝候选（不写盘）。
"""

from __future__ import annotations

import inspect
import json
from pathlib import Path
from types import SimpleNamespace

from researchclaw.pipeline import stage10_probe_transaction as txn
from researchclaw.pipeline.stage_impls import _code_generation as cg


def _steps(**status):
    return [{"step": name, "ok": ok} for name, ok in status.items()]


def _prev_probe():
    return SimpleNamespace(
        ok=False,
        failed_step="monitor:VolMonitor",
        layer="hard_fail",
        files=["monitors.py"],
        steps=_steps(
            import_modules=True,
            dataset_shape=True,
            **{"train:train_model": True, "monitor:VolMonitor": False},
        ),
    )


def _candidate_probe(*, train_ok=True, monitor_ok=True):
    ok = train_ok and monitor_ok
    return SimpleNamespace(
        ok=ok,
        failed_step=(
            None if ok
            else ("train:train_model" if not train_ok else "monitor:VolMonitor")
        ),
        layer="ok" if ok else "hard_fail",
        steps=_steps(
            import_modules=True,
            dataset_shape=True,
            **{
                "train:train_model": train_ok,
                "monitor:VolMonitor": monitor_ok,
            },
        ),
    )


# --------------------------------------------------------------- 纯函数
def test_step_maps_detect_regressions_and_fixes() -> None:
    prev = _prev_probe()
    candidate = _candidate_probe(train_ok=False, monitor_ok=True)
    assert txn.step_regressions(prev, candidate) == ["train:train_model"]
    assert txn.step_fixes(prev, candidate) == ["monitor:VolMonitor"]
    assert txn.probe_failed_steps(prev) == ["monitor:VolMonitor"]
    assert txn.alignment_hard_codes(
        SimpleNamespace(hard_failures=[
            {"code": "core_monitor_missing"},
            {"code": "topic_terms_missing"},
            {"code": "core_monitor_missing"},
        ])
    ) == ["core_monitor_missing", "topic_terms_missing"]
    assert txn.alignment_hard_codes(None) == []


# --------------------------------------------------------------- 事务化预验
def _setup_exp(tmp_path: Path) -> Path:
    exp = tmp_path / "experiment"
    exp.mkdir()
    (exp / "monitors.py").write_text("VALUE = 1\n", encoding="utf-8")
    (exp / "data.py").write_text("DATA = 1\n", encoding="utf-8")
    return exp


def test_validate_accepts_fix_without_regression_and_keeps_exp_dir_untouched(
    tmp_path: Path,
) -> None:
    exp = _setup_exp(tmp_path)
    seen: dict[str, object] = {}

    def fake_probe(project: Path, **kwargs):
        seen["project"] = project
        seen["kwargs"] = kwargs
        seen["code"] = (Path(project) / "monitors.py").read_text(encoding="utf-8")
        return _candidate_probe(train_ok=True, monitor_ok=True)

    verdict = txn.validate_probe_candidate(
        {"monitors.py": "VALUE = 2\n", "data.py": "DATA = 1\n"},
        exp_dir=exp,
        previous_probe=_prev_probe(),
        run_probe_fn=fake_probe,
        timeout_sec=30,
        min_samples=64,
        layers="v1",
        expected_monitors=["VolMonitor"],
    )
    assert verdict.accepted is True
    assert verdict.reason == ""
    assert verdict.fixed == ["monitor:VolMonitor"]
    assert verdict.regressions == []
    assert verdict.candidate_digest.startswith("sha256:")
    assert Path(seen["project"]) != exp
    assert seen["code"] == "VALUE = 2\n"
    assert (exp / "monitors.py").read_text(encoding="utf-8") == "VALUE = 1\n"
    payload = verdict.as_dict()
    assert payload["steps_before"]["monitor:VolMonitor"] is False
    assert payload["steps_after"]["monitor:VolMonitor"] is True
    assert payload["failed_before"] == ["monitor:VolMonitor"]
    assert payload["failed_after"] == []
    assert "elapsed_sec" in payload


def test_validate_rejects_regression_and_rolls_back(tmp_path: Path) -> None:
    exp = _setup_exp(tmp_path)

    def fake_probe(project: Path, **kwargs):
        return _candidate_probe(train_ok=False, monitor_ok=True)

    verdict = txn.validate_probe_candidate(
        {"monitors.py": "VALUE = 2\n", "data.py": "DATA = 1\n"},
        exp_dir=exp,
        previous_probe=_prev_probe(),
        run_probe_fn=fake_probe,
    )
    assert verdict.accepted is False
    assert verdict.reason == "regression"
    assert verdict.regressions == ["train:train_model"]
    assert verdict.fixed == ["monitor:VolMonitor"]
    assert (exp / "monitors.py").read_text(encoding="utf-8") == "VALUE = 1\n"
    diff = verdict.as_dict()["diff"]
    assert "train:train_model" in diff and "regressed" in diff


def test_validate_rejects_no_progress_timeout_and_error(tmp_path: Path) -> None:
    exp = _setup_exp(tmp_path)
    unchanged = txn.validate_probe_candidate(
        {"monitors.py": "VALUE = 2\n"},
        exp_dir=exp,
        previous_probe=_prev_probe(),
        run_probe_fn=lambda project, **kw: _candidate_probe(
            train_ok=True, monitor_ok=False,
        ),
    )
    assert unchanged.accepted is False
    assert unchanged.reason == "no_progress"

    timed_out = txn.validate_probe_candidate(
        {"monitors.py": "VALUE = 2\n"},
        exp_dir=exp,
        previous_probe=_prev_probe(),
        run_probe_fn=lambda project, **kw: SimpleNamespace(
            ok=False, failed_step="timeout", layer="hard_fail", steps=[],
        ),
    )
    assert timed_out.accepted is False
    assert timed_out.reason == "timeout"

    def boom(project: Path, **kwargs):
        raise RuntimeError("runner crashed")

    crashed = txn.validate_probe_candidate(
        {"monitors.py": "VALUE = 2\n"},
        exp_dir=exp,
        previous_probe=_prev_probe(),
        run_probe_fn=boom,
    )
    assert crashed.accepted is False
    assert crashed.reason == "probe_error"
    assert "runner crashed" in crashed.error


# --------------------------------------------------------------- 循环接线
def test_preflight_helper_records_trace_row(tmp_path: Path) -> None:
    exp = _setup_exp(tmp_path)
    stage_dir = tmp_path / "stage-10"
    stage_dir.mkdir()
    verdict = cg._preflight_probe_candidate(
        {"monitors.py": "VALUE = 2\n", "data.py": "DATA = 1\n"},
        stage_dir=stage_dir,
        exp_dir=exp,
        previous_probe=_prev_probe(),
        target="monitors.py",
        round_no=1,
        timeout_sec=30,
        min_samples=64,
        layers="v1",
        expected_monitors=None,
        run_probe_fn=lambda project, **kw: _candidate_probe(
            train_ok=False, monitor_ok=True,
        ),
    )
    assert verdict.accepted is False
    assert verdict.reason == "regression"
    rows = [
        json.loads(line)
        for line in (stage_dir / "repair_trace.jsonl").read_text(
            encoding="utf-8",
        ).splitlines()
        if line.strip()
    ]
    preflight = [r for r in rows if r.get("phase") == "probe_candidate_preflight"]
    assert len(preflight) == 1
    row = preflight[0]
    assert row["file"] == "monitors.py"
    assert row["accepted"] == []
    assert row["rejected"] == ["monitors.py"]
    assert row["reason"] == "regression"
    assert row["verdict"] == "regression"
    assert row["verdict_accepted"] is False
    assert row["verdict_reason"] == "regression"
    assert row["regressions"] == ["train:train_model"]
    assert row["fixed"] == ["monitor:VolMonitor"]
    assert row["candidate_digest"].startswith("sha256:")
    assert row["steps_before"]["monitor:VolMonitor"] is False
    assert row["steps_after"]["train:train_model"] is False
    assert "elapsed_sec" in row
    # 原文件未被候选覆盖
    assert (exp / "monitors.py").read_text(encoding="utf-8") == "VALUE = 1\n"


def test_probe_issues_with_alignment_surfaces_hard_codes() -> None:
    assert cg._probe_issues_with_alignment("trace", []) == "trace"
    text = cg._probe_issues_with_alignment(
        "trace", ["core_monitor_missing", "topic_terms_missing"],
    )
    assert "Alignment hard failures: core_monitor_missing, topic_terms_missing" in text


def test_probe_repair_loop_uses_preflight_guard() -> None:
    assert cg.PROBE_CANDIDATE_PREFLIGHT is True
    assert cg.PROBE_REPAIR_ROUNDS == 3
    source = inspect.getsource(cg._execute_code_generation_impl)
    assert "_preflight_probe_candidate(" in source
    assert "PROBE_CANDIDATE_PREFLIGHT" in source
    assert "alignment_hard_failures" in source
    assert "_probe_issues_with_alignment" in source
    assert source.index("_preflight_probe_candidate(") < source.index(
        "_probe_path.write_text(_probe_fixed",
    )
