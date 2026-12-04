"""Tests for P-277 stage lineage registration (D-277-1/2/3/6/7)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from researchclaw.evidence.artifact_node import load_nodes
from researchclaw.evidence.lineage import (
    LLM_TRACE_NAME,
    register_stage_lineage,
)
from researchclaw.pipeline.stage10_gates import read_gate_report
from researchclaw.runtime.action_ledger import query_actions


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _setup_run(tmp_path: Path) -> Path:
    run_dir = tmp_path / "run"
    _write(run_dir, "stage-01/goal.md", "# goal\n")
    _write(run_dir, "stage-02/problem_tree.md", "# tree\n")
    _write(run_dir, "stage-02/runs/a.json", "{}\n")
    _write(run_dir, "stage-02/runs/sub/b.json", "{}\n")
    _write(run_dir, "stage-02/runs/__pycache__/x.pyc", "cache")
    _write(run_dir, "stage-02/runs/scratch.tmp", "tmp")
    return run_dir


def test_directory_expansion_manifest_and_inputs(tmp_path: Path) -> None:
    run_dir = _setup_run(tmp_path)

    report = register_stage_lineage(
        run_dir,
        run_id="r1",
        stage=2,
        stage_name="PROBLEM_DECOMPOSE",
        artifacts=("problem_tree.md", "runs/"),
        attempt=3,
    )

    assert report["ok"] is True
    manifest = json.loads(
        (run_dir / "stage-02" / "manifest.json").read_text(encoding="utf-8")
    )
    assert "problem_tree.md" in manifest
    assert "runs/a.json" in manifest
    assert "runs/sub/b.json" in manifest
    assert "manifest.json" not in manifest
    assert not any(name.endswith((".pyc", ".tmp")) for name in manifest)

    nodes = load_nodes(run_dir)
    locators = {node.locator for node in nodes}
    assert "stage-02/runs/a.json" in locators
    assert "stage-02/runs/sub/b.json" in locators
    assert "stage-02/runs/__pycache__/x.pyc" not in locators
    node = next(n for n in nodes if n.locator == "stage-02/problem_tree.md")
    assert node.producer["attempt"] == 3
    assert "stage-01/goal.md" in node.input_files


def test_llm_trace_becomes_action_ledger(tmp_path: Path) -> None:
    run_dir = _setup_run(tmp_path)
    trace = run_dir / "stage-02" / LLM_TRACE_NAME
    trace.parent.mkdir(parents=True, exist_ok=True)
    trace.write_text(
        json.dumps({
            "ts": "2026-12-04T00:00:00+00:00",
            "model": "m1",
            "prompt_sha256": "sha256:p1",
            "response_sha256": "sha256:r1",
            "status": "ok",
        }) + "\n"
        + json.dumps({
            "ts": "2026-12-04T00:00:01+00:00",
            "model": "m1",
            "prompt_sha256": "sha256:p2",
            "response_sha256": "sha256:r2",
            "status": "ok",
        }) + "\n",
        encoding="utf-8",
    )

    report = register_stage_lineage(
        run_dir,
        run_id="r1",
        stage=2,
        stage_name="PROBLEM_DECOMPOSE",
        artifacts=("problem_tree.md",),
        event_seq_start=4,
        event_seq_end=9,
    )

    assert report["actions"] == 2
    rows = query_actions(run_dir, tool="stage.llm_chat")
    assert len(rows) == 2
    assert rows[0]["params_sha256"].startswith("sha256:")
    assert rows[0]["event_seq_call"] == 4
    assert rows[0]["event_seq_result"] == 9


def test_registration_failure_is_visible_and_strict_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_dir = _setup_run(tmp_path)

    def _boom(*_args: object, **_kwargs: object) -> dict:
        raise OSError("disk full")

    monkeypatch.setattr(
        "researchclaw.evidence.lineage.write_stage_manifest", _boom
    )

    strict = register_stage_lineage(
        run_dir,
        run_id="r1",
        stage=2,
        stage_name="PROBLEM_DECOMPOSE",
        policy="strict",
    )
    assert strict["ok"] is False
    gates = read_gate_report(run_dir / "stage-02")["gates"]
    record = next(g for g in gates if g["gate"] == "lineage")
    assert record["status"] == "fail"
    assert record["extra"]["code"] == "E_ARTIFACT_REGISTER"
    assert (run_dir / "stage-02" / "lineage_report.json").is_file()

    warn = register_stage_lineage(
        run_dir,
        run_id="r1",
        stage=2,
        stage_name="PROBLEM_DECOMPOSE",
        policy="warn",
    )
    assert warn["ok"] is False
    gates = read_gate_report(run_dir / "stage-02")["gates"]
    assert gates[-1]["status"] == "warn"
