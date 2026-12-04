"""Tests for P-277 read-only lineage audit (D-277-4/5/8)."""

from __future__ import annotations

import json
from pathlib import Path

from researchclaw.cli import build_parser, cmd_audit
from researchclaw.evidence.lineage import audit_lineage, register_stage_lineage
from researchclaw.runtime.event_log import EventLog


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _register(run_dir: Path, stage: int, name: str, artifacts: tuple[str, ...]) -> None:
    report = register_stage_lineage(
        run_dir,
        run_id="r1",
        stage=stage,
        stage_name=name,
        artifacts=artifacts,
    )
    assert report["ok"] is True


def _setup_run(tmp_path: Path) -> Path:
    run_dir = tmp_path / "run"
    _write(run_dir, "stage-01/goal.md", "# goal\n")
    _register(run_dir, 1, "TOPIC_INIT", ("goal.md",))
    _write(run_dir, "stage-02/problem_tree.md", "# tree\n")
    _write(run_dir, "stage-02/runs/a.json", "{}\n")
    _write(run_dir, "stage-02/llm_calls.jsonl", json.dumps({
        "ts": "2026-12-04T00:00:00+00:00",
        "model": "m1",
        "prompt_sha256": "sha256:p1",
        "response_sha256": "sha256:r1",
        "status": "ok",
    }) + "\n")
    _register(run_dir, 2, "PROBLEM_DECOMPOSE", ("problem_tree.md", "runs/"))
    EventLog(run_dir, "r1").append("run.started", {"stage": 1})
    return run_dir


def test_audit_is_consistent_for_registered_run(tmp_path: Path) -> None:
    run_dir = _setup_run(tmp_path)

    report = audit_lineage(run_dir)

    assert report["consistent"] is True
    assert report["checked"]["manifests"] == 2
    assert report["checked"]["nodes"] >= 3
    assert report["checked"]["actions"] == 1


def test_audit_detects_file_drift(tmp_path: Path) -> None:
    run_dir = _setup_run(tmp_path)
    (run_dir / "stage-02" / "problem_tree.md").write_text("# changed\n", encoding="utf-8")

    report = audit_lineage(run_dir)

    assert report["consistent"] is False
    kinds = {diff["kind"] for diff in report["diffs"]}
    assert "manifest" in kinds
    assert "consistency" in kinds


def test_audit_detects_missing_manifest(tmp_path: Path) -> None:
    run_dir = _setup_run(tmp_path)
    (run_dir / "stage-01" / "manifest.json").unlink()

    report = audit_lineage(run_dir)

    assert report["consistent"] is False
    assert any(
        diff["kind"] == "manifest" and "missing" in diff["reason"]
        for diff in report["diffs"]
    )


def test_audit_detects_ledger_and_event_tamper(tmp_path: Path) -> None:
    run_dir = _setup_run(tmp_path)
    actions = run_dir / "actions.jsonl"
    lines = actions.read_text(encoding="utf-8").splitlines()
    lines[0] = lines[0].replace('"status":"ok"', '"status":"error"')
    actions.write_text("\n".join(lines) + "\n", encoding="utf-8")

    events = run_dir / "events.jsonl"
    event_lines = events.read_text(encoding="utf-8").splitlines()
    event = json.loads(event_lines[0])
    event["payload"]["stage"] = 99
    event_lines[0] = json.dumps(event)
    events.write_text("\n".join(event_lines) + "\n", encoding="utf-8")

    report = audit_lineage(run_dir)

    kinds = {diff["kind"] for diff in report["diffs"]}
    assert "ledger" in kinds
    assert "events" in kinds


def test_cli_audit_lineage_dispatch(tmp_path: Path, capsys) -> None:
    run_dir = _setup_run(tmp_path)

    args = build_parser().parse_args(
        ["audit", "lineage", "--run-dir", str(run_dir), "--json"]
    )
    assert args.what == "lineage"
    assert cmd_audit(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["consistent"] is True
