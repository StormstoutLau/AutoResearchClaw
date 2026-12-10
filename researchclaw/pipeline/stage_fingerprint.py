"""P-347 U-3: Stage 10 success fingerprints for cross-run continuation (B-40).

A green Stage 10 currently leaves only logs and gates — nothing machine
readable that a later run of the same project/topic can learn from.  This
module writes a metadata-only fingerprint:

    stage-10/stage_fingerprint.json          (per-run artifact)
    <memory>/success/<project_key>.jsonl     (cross-run index)

The fingerprint carries file digests, line counts and monitor class names —
never source code — so a future run can reuse the *contract shape* of a
successful attempt without copying (possibly stale) code.

Design: spec/arc-cross-run-memory/DESIGN.md §5.3
Plan:   spec/arc-cross-run-memory/IMPLEMENTATION.md §3.3
"""
from __future__ import annotations

import ast
import hashlib
import json
import logging
import os
from pathlib import Path

from researchclaw.pipeline.stage10_gates import GATE_REPORT

logger = logging.getLogger(__name__)

SCHEMA = "stage10-fingerprint/v1"
FINGERPRINT_NAME = "stage_fingerprint.json"
SUCCESS_SUBDIR = "success"

#: all seven gates must be ``pass`` (and the probe ``ok``) to count as green.
REQUIRED_GATES = (
    "alignment",
    "metric_scan",
    "smoke",
    "probe",
    "entrypoint",
    "evidence",
    "grant",
)


def _sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _read_gate_status(stage_dir: Path) -> dict[str, str]:
    try:
        payload = json.loads((Path(stage_dir) / GATE_REPORT).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict) or not isinstance(payload.get("gates"), list):
        return {}
    latest: dict[str, str] = {}
    for record in payload["gates"]:
        if not isinstance(record, dict):
            continue
        gate = str(record.get("gate", ""))
        if gate:
            latest[gate] = str(record.get("status", ""))
    return latest


def _read_probe_ok(stage_dir: Path) -> bool | None:
    try:
        payload = json.loads(
            (Path(stage_dir) / "integration_probe.json").read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError):
        return None
    if isinstance(payload, dict):
        return bool(payload.get("ok"))
    return None


def _read_max_attempt(stage_dir: Path) -> int:
    """Largest ``attempt`` recorded across gates (0 when none carry one)."""
    try:
        payload = json.loads((Path(stage_dir) / GATE_REPORT).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0
    if not isinstance(payload, dict) or not isinstance(payload.get("gates"), list):
        return 0
    best = 0
    for record in payload["gates"]:
        if not isinstance(record, dict):
            continue
        try:
            best = max(best, int(record.get("attempt", 0) or 0))
        except (TypeError, ValueError):
            continue
    return best


def _monitor_classes(methods_path: Path) -> list[str]:
    try:
        tree = ast.parse(methods_path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return []
    names: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name not in names:
            names.append(node.name)
        if len(names) >= 20:
            break
    return names


def build_fingerprint(
    stage_dir: Path,
    run_dir: Path,
    *,
    metric: str,
    gates: dict[str, str] | None = None,
    probe_ok: bool | None = None,
    attempts: int | None = None,
    elapsed_sec: float | None = None,
) -> dict:
    """Build the fingerprint dict; disk reads fill anything left ``None``."""
    stage_dir = Path(stage_dir)
    run_dir = Path(run_dir)
    if gates is None:
        gates = _read_gate_status(stage_dir)
    if probe_ok is None:
        probe_ok = _read_probe_ok(stage_dir) or False
    if attempts is None:
        attempts = _read_max_attempt(stage_dir)

    files: list[dict[str, object]] = []
    exp_dir = stage_dir / "experiment"
    if exp_dir.is_dir():
        for child in sorted(exp_dir.glob("*.py")):
            try:
                data = child.read_bytes()
            except OSError:
                continue
            files.append({
                "name": child.name,
                "sha256": _sha256_bytes(data),
                "lines": data.decode("utf-8", errors="replace").count("\n") + 1,
            })

    blueprint = stage_dir / "architecture_spec.yaml"
    blueprint_sha256 = ""
    if blueprint.is_file():
        try:
            blueprint_sha256 = _sha256_bytes(blueprint.read_bytes())
        except OSError:
            blueprint_sha256 = ""

    topic_sha256 = ""
    monitor_classes: list[str] = []
    try:
        from researchclaw.memory.lesson_index import read_run_topic, topic_key

        topic_sha256 = topic_key(read_run_topic(run_dir))
    except Exception:  # noqa: BLE001 - identity is best-effort
        logger.debug("topic hash unavailable", exc_info=True)
    methods = exp_dir / "methods.py"
    if methods.is_file():
        monitor_classes = _monitor_classes(methods)

    try:
        from researchclaw.pipeline.step_journal import code_version

        version = code_version()
    except Exception:  # noqa: BLE001
        version = ""

    return {
        "schema": SCHEMA,
        "run_id": run_dir.name,
        "topic_sha256": topic_sha256,
        "metric": str(metric or ""),
        "blueprint_sha256": blueprint_sha256,
        "files": files,
        "monitor_classes": monitor_classes,
        "gates": dict(gates or {}),
        "probe_ok": bool(probe_ok),
        "attempts": int(attempts or 0),
        "elapsed_sec": float(elapsed_sec or 0.0),
        "code_version": version,
    }


def is_green(fingerprint: dict) -> bool:
    gates = fingerprint.get("gates") or {}
    return bool(fingerprint.get("probe_ok")) and all(
        gates.get(gate) == "pass" for gate in REQUIRED_GATES
    )


def write_fingerprint(stage_dir: Path, fingerprint: dict) -> Path | None:
    """Persist the fingerprint; ``None`` (no write) unless the run is green."""
    if not is_green(fingerprint):
        return None
    stage_dir = Path(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)
    target = stage_dir / FINGERPRINT_NAME
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(fingerprint, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    os.replace(tmp, target)
    return target


def _success_index_path(project_key: str, store_dir: Path | None) -> Path:
    from researchclaw.memory.lesson_index import memory_store_dir

    root = Path(store_dir) if store_dir is not None else memory_store_dir(None)
    return root / SUCCESS_SUBDIR / f"{project_key}.jsonl"


def upsert_success_index(
    run_dir: Path,
    fingerprint: dict,
    *,
    store_dir: Path | None = None,
) -> bool:
    """Append the fingerprint to the cross-run success index (best-effort)."""
    try:
        from researchclaw.memory.lesson_index import project_key

        path = _success_index_path(project_key(Path(run_dir).parent), store_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(fingerprint, ensure_ascii=False) + "\n")
        return True
    except OSError as exc:
        logger.warning("success index append failed: %s", exc)
        return False
    except Exception:  # noqa: BLE001 - index is an enhancement
        logger.debug("success index append skipped", exc_info=True)
        return False


def load_success(
    project_key: str,
    topic_key: str,
    metric: str,
    *,
    store_dir: Path | None = None,
) -> dict | None:
    """Latest green fingerprint matching project + topic + metric."""
    path = _success_index_path(project_key, store_dir)
    if not path.is_file() or not topic_key:
        return None
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    hit: dict | None = None
    for line in lines:
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        if (
            payload.get("topic_sha256") == topic_key
            and payload.get("metric") == metric
            and payload.get("probe_ok")
        ):
            hit = payload
    return dict(hit) if hit is not None else None


def render_success_block(fingerprint: dict, *, budget_chars: int = 400) -> str:
    """Render the metadata-only reference block (never code, ≤ budget)."""
    gates = fingerprint.get("gates") or {}
    passed = sum(1 for gate in REQUIRED_GATES if gates.get(gate) == "pass")
    monitors = ", ".join(str(m) for m in (fingerprint.get("monitor_classes") or [])[:4])
    body = (
        "## Prior successful Stage 10 run (same project+topic) — metadata only, "
        "never copy its code\n"
        f"metric={fingerprint.get('metric', '')}; "
        f"monitors={monitors or 'n/a'}; "
        f"files={len(fingerprint.get('files') or [])}; "
        f"gates={passed}/{len(REQUIRED_GATES)} pass; "
        f"attempts={fingerprint.get('attempts', 0)}"
    )
    return body[: max(0, int(budget_chars))]
