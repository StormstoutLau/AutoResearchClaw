"""Stage lineage and read-only audit wiring (P-277).

Three additive records are produced for every DONE stage:

* ``stage-NN/manifest.json`` — SHA256 of the stage's files (D-277-1);
* ``artifacts/nodes.jsonl`` — per-file nodes with input file edges (D-277-3);
* ``actions.jsonl`` — one ledger row per LLM call (D-277-2), digests only.

Registration never changes a stage's success semantics unless
``lineage.policy=strict``; the audit command is always read-only (D-277-4/5).
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from researchclaw.evidence.artifact_node import (
    is_excluded_artifact,
    load_nodes,
    register_stage_artifacts,
    verify_tree,
)
from researchclaw.hitl.checksums import compute_sha256
from researchclaw.runtime.action_ledger import ActionLedger
from researchclaw.runtime.event_log import EventLog

E_ARTIFACT_REGISTER = "E_ARTIFACT_REGISTER"
LINEAGE_POLICIES = ("warn", "strict")
MANIFEST_NAME = "manifest.json"
REPORT_NAME = "lineage_report.json"
LLM_TRACE_NAME = "llm_calls.jsonl"

_STAGE_DIR_RE = re.compile(r"^stage-(\d{2})(_v\d+)?$")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256_file(path: Path) -> str:
    return "sha256:" + compute_sha256(path)


def normalize_policy(policy: str | None) -> str:
    value = str(policy or "warn").strip().lower()
    return value if value in LINEAGE_POLICIES else "warn"


def _stage_dirs(run_dir: Path) -> list[Path]:
    return [
        path
        for path in sorted(run_dir.iterdir())
        if path.is_dir() and _STAGE_DIR_RE.match(path.name)
    ]


def _stage_manifest(stage_dir: Path) -> dict[str, str]:
    """SHA256 for every non-transient file under *stage_dir*."""
    manifest: dict[str, str] = {}
    if not stage_dir.is_dir():
        return manifest
    for path in sorted(stage_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(stage_dir).as_posix()
        if is_excluded_artifact(rel):
            continue
        try:
            manifest[rel] = compute_sha256(path)
        except OSError:
            manifest[rel] = "ERROR"
    return manifest


def write_stage_manifest(run_dir: Path, stage: int) -> dict[str, str]:
    """Write ``stage-NN/manifest.json`` atomically and return it."""
    stage_dir = Path(run_dir) / f"stage-{int(stage):02d}"
    manifest = _stage_manifest(stage_dir)
    if not stage_dir.is_dir():
        return manifest
    payload = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
    fd, tmp = tempfile.mkstemp(
        dir=str(stage_dir), prefix=".manifest.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
        os.replace(tmp, stage_dir / "manifest.json")
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return manifest


def _prior_entry(run_dir: Path, stage: int, entry: str) -> Path | None:
    """Resolve one contract input name to the newest earlier stage copy."""
    name = str(entry).strip().strip("/").replace("\\", "/")
    for stage_dir in reversed(_stage_dirs(run_dir)):
        match = _STAGE_DIR_RE.match(stage_dir.name)
        if match is None:
            continue
        number = int(match.group(1))
        if number >= int(stage):
            continue
        candidate = stage_dir / name
        if candidate.is_file() or candidate.is_dir():
            return candidate
    return None


def _hash_entries(run_dir: Path, path: Path) -> dict[str, str]:
    """Content hashes for a file or every non-transient file in a directory."""
    if path.is_file():
        rel = path.relative_to(run_dir).as_posix()
        return {rel: _sha256_file(path)} if not is_excluded_artifact(rel) else {}
    out: dict[str, str] = {}
    if not path.is_dir():
        return out
    for child in sorted(path.rglob("*")):
        if not child.is_file():
            continue
        rel = child.relative_to(run_dir).as_posix()
        if is_excluded_artifact(rel):
            continue
        out[rel] = _sha256_file(child)
    return out


def collect_stage_inputs(run_dir: Path, stage: int) -> dict[str, str]:
    """Concrete input files (locator -> hash) declared by the stage contract."""
    run_dir = Path(run_dir)
    try:
        from researchclaw.pipeline.contracts import CONTRACTS
        from researchclaw.pipeline.stages import Stage

        contract = CONTRACTS.get(Stage(int(stage)))
    except Exception:  # noqa: BLE001 - lineage must not depend on stage import
        contract = None
    if contract is None:
        return {}
    inputs: dict[str, str] = {}
    for entry in contract.input_files:
        target = _prior_entry(run_dir, int(stage), entry)
        if target is not None:
            inputs.update(_hash_entries(run_dir, target))
    return inputs


def _stage_entries(stage_dir: Path) -> list[str]:
    """Top-level stage entries eligible for registration."""
    if not stage_dir.is_dir():
        return []
    return [
        child.name
        for child in sorted(stage_dir.iterdir())
        if not is_excluded_artifact(child.name)
    ]


def _stage_nodes(run_dir: Path, stage: int) -> dict[str, Any]:
    return {
        node.locator: node
        for node in load_nodes(run_dir)
        if int(node.producer.get("stage", -1)) == int(stage)
    }


def _read_trace(stage_dir: Path) -> list[dict]:
    path = stage_dir / LLM_TRACE_NAME
    if not path.is_file():
        return []
    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _record_llm_actions(
    run_dir: Path,
    run_id: str,
    stage: int,
    stage_name: str,
    inputs: Mapping[str, str],
    nodes: Mapping[str, Any],
    event_seq_start: int | None,
    event_seq_end: int | None,
) -> int:
    """Append one action-ledger row per traced LLM call (digests only)."""
    trace = _read_trace(Path(run_dir) / f"stage-{int(stage):02d}")
    if not trace:
        return 0
    input_paths = [
        Path(run_dir) / loc for loc in inputs if (Path(run_dir) / loc).is_file()
    ]
    output_paths = [
        Path(run_dir) / node.locator
        for node in nodes.values()
        if (Path(run_dir) / node.locator).is_file()
    ]
    ledger = ActionLedger(run_dir, run_id or Path(run_dir).name, fsync=False)
    for index, call in enumerate(trace):
        ledger.record(
            "stage.llm_chat",
            params={
                "stage": int(stage),
                "stage_name": stage_name,
                "model": str(call.get("model") or ""),
                "prompt_sha256": str(call.get("prompt_sha256") or ""),
                "response_sha256": str(call.get("response_sha256") or ""),
            },
            # Hashing every artifact once is enough; later rows stay cheap.
            inputs=input_paths if index == 0 else (),
            outputs=output_paths if index == 0 else (),
            event_seq_call=event_seq_start,
            event_seq_result=event_seq_end,
            status=str(call.get("status") or "ok"),
        )
    return len(trace)


def _write_failure_report(
    stage_dir: Path, stage: int, policy: str, detail: str
) -> None:
    payload = {
        "stage": int(stage),
        "ok": False,
        "code": E_ARTIFACT_REGISTER,
        "detail": detail,
        "policy": policy,
        "written": _now_iso(),
    }
    try:
        (stage_dir / "lineage_report.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError:
        pass
    try:
        from researchclaw.pipeline.stage10_gates import record_gate

        record_gate(
            stage_dir,
            "lineage",
            "fail" if policy == "strict" else "warn",
            exit_class="artifact_register",
            reason=detail[:500],
            extra={"code": E_ARTIFACT_REGISTER},
        )
    except Exception:  # noqa: BLE001 - failure reporting is best effort
        pass


def register_stage_lineage(
    run_dir: Path,
    *,
    run_id: str,
    stage: int,
    stage_name: str,
    artifacts: Iterable[str] = (),
    attempt: int = 1,
    policy: str = "warn",
    event_seq_start: int | None = None,
    event_seq_end: int | None = None,
) -> dict:
    """Write manifest, artifact nodes and the LLM action ledger for a stage.

    Returns ``{"ok": bool, "errors": [...], ...}``; never raises.  A failure is
    recorded as ``E_ARTIFACT_REGISTER`` in the stage gate report and only
    blocks the stage when *policy* is ``strict`` (D-277-7).
    """
    run_dir = Path(run_dir)
    stage = int(stage)
    policy = normalize_policy(policy)
    stage_dir = run_dir / f"stage-{stage:02d}"
    report: dict = {
        "stage": stage,
        "ok": True,
        "policy": policy,
        "manifest": {},
        "nodes": 0,
        "actions": 0,
        "errors": [],
    }
    try:
        report["manifest"] = write_stage_manifest(run_dir, stage)
        inputs = collect_stage_inputs(run_dir, stage)
        entries = _stage_entries(stage_dir)
        register_stage_artifacts(
            run_dir,
            stage,
            stage_name,
            entries if entries else tuple(artifacts),
            attempt=int(attempt),
            input_files=inputs,
        )
        nodes = _stage_nodes(run_dir, stage)
        report["nodes"] = len(nodes)
        report["actions"] = _record_llm_actions(
            run_dir,
            run_id,
            stage,
            stage_name,
            inputs,
            nodes,
            event_seq_start,
            event_seq_end,
        )
    except Exception as exc:  # noqa: BLE001 - reported, not raised
        detail = f"{type(exc).__name__}: {exc}"
        report["ok"] = False
        report["errors"].append({"code": E_ARTIFACT_REGISTER, "detail": detail})
        _write_failure_report(stage_dir, stage, policy, detail)
    return report


def audit_lineage(run_dir: Path, *, run_id: str | None = None) -> dict:
    """Read-only verification of manifests, nodes, the ledger and the log."""
    run_dir = Path(run_dir)
    diffs: list[dict] = []
    checked: dict[str, int] = {
        "stages": 0,
        "manifests": 0,
        "manifest_files": 0,
        "nodes": 0,
        "actions": 0,
        "events": 0,
    }
    stage_dirs = _stage_dirs(run_dir)
    checked["stages"] = len(stage_dirs)
    nodes = load_nodes(run_dir)
    checked["nodes"] = len(nodes)
    by_locator = {node.locator: node for node in nodes}

    for stage_dir in stage_dirs:
        manifest_path = stage_dir / MANIFEST_NAME
        if not manifest_path.is_file():
            diffs.append({
                "kind": "manifest",
                "stage": stage_dir.name,
                "reason": "missing manifest.json",
            })
            continue
        checked["manifests"] += 1
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            diffs.append({
                "kind": "manifest",
                "stage": stage_dir.name,
                "reason": f"unreadable manifest: {exc}",
            })
            continue
        if not isinstance(manifest, dict):
            diffs.append({
                "kind": "manifest",
                "stage": stage_dir.name,
                "reason": "manifest is not an object",
            })
            continue
        checked["manifest_files"] += len(manifest)
        for rel, expected in manifest.items():
            path = stage_dir / rel
            if not path.is_file():
                diffs.append({
                    "kind": "manifest",
                    "stage": stage_dir.name,
                    "file": rel,
                    "reason": "missing file",
                })
                continue
            actual = compute_sha256(path)
            if actual != expected:
                diffs.append({
                    "kind": "manifest",
                    "stage": stage_dir.name,
                    "file": rel,
                    "reason": "hash mismatch",
                })
            node = by_locator.get(f"{stage_dir.name}/{rel}")
            if node is None:
                diffs.append({
                    "kind": "consistency",
                    "stage": stage_dir.name,
                    "file": rel,
                    "reason": "no artifact node",
                })
            elif node.content_hash != "sha256:" + actual:
                diffs.append({
                    "kind": "consistency",
                    "stage": stage_dir.name,
                    "file": rel,
                    "reason": "node hash differs from manifest",
                })
        prefix = stage_dir.name + "/"
        for node in nodes:
            if node.locator.startswith(prefix):
                rel = node.locator[len(prefix):]
                if rel not in manifest:
                    diffs.append({
                        "kind": "consistency",
                        "stage": stage_dir.name,
                        "file": rel,
                        "reason": "node without manifest entry",
                    })

    for error in verify_tree(run_dir, nodes):
        diffs.append({"kind": "node", **error})

    ledger = ActionLedger(run_dir, run_id or run_dir.name, fsync=False)
    ledger_ok, ledger_msg = ledger.verify_chain()
    checked["actions"] = ledger.count
    if not ledger_ok:
        diffs.append({"kind": "ledger", "reason": ledger_msg})

    log = EventLog(run_dir, run_id or run_dir.name, read_only=True, fsync=False)
    events_ok, events_msg = log.verify_chain()
    checked["events"] = log.count
    if not events_ok:
        diffs.append({"kind": "events", "reason": events_msg})

    return {
        "consistent": not diffs,
        "run_dir": str(run_dir),
        "checked": checked,
        "diffs": diffs,
    }
