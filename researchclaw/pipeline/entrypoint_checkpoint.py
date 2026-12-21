"""P-342: keep the last contract-complete ``main.py`` and restore it once.

The p340 run produced a valid entrypoint (4924 B, ``sha256=adcc…``) and then
lost it to an unguarded exec-fix merge (a byte-identical copy of ``config.py``).
No later guard could help because the only good copy was already gone.

This module stores the last good entrypoint outside ``experiment/`` (so it can
never be executed as a deliverable) and restores it only when the final gate is
about to fail.  Every read re-verifies the hash and re-runs the contract; the
metadata is never trusted on its own.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from researchclaw.pipeline.codegen_evidence import (
    contract_delta_problems,
    missing_symbols,
    normalize_metric,
)
from researchclaw.pipeline.entrypoint_contract import entrypoint_issues

SCHEMA = "entrypoint-checkpoint/v1"
CHECKPOINT_CODE = "entrypoint_last_good.py"
CHECKPOINT_META = "entrypoint_last_good.json"


def _digest(text: str) -> str:
    return "sha256:" + hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def _write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


@dataclass(frozen=True)
class CheckpointMeta:
    """Metadata written next to the snapshot (never trusted without a rehash)."""

    sha256: str
    bytes: int
    source: str
    saved_at: str
    metric: str


def save(
    stage_dir: str | Path,
    code: str,
    *,
    source: str,
    metric: str = "",
    blueprint: Mapping[str, Any] | None = None,
) -> CheckpointMeta | None:
    """Persist ``code`` when it is a complete entrypoint; else ``None``.

    ``blueprint`` is optional so the CodeAgent can call this before a blueprint
    is persisted; when present, declared ``main.py`` symbols are required too.
    """
    text = str(code or "")
    if not text.strip() or entrypoint_issues(text, metric=metric or None):
        return None
    if blueprint is not None and missing_symbols(blueprint, "main.py", text):
        return None

    stage = Path(stage_dir)
    stage.mkdir(parents=True, exist_ok=True)
    _write_atomic(stage / CHECKPOINT_CODE, text)
    meta = CheckpointMeta(
        sha256=_digest(text),
        bytes=len(text.encode("utf-8")),
        source=str(source or "unknown"),
        saved_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        metric=normalize_metric(metric),
    )
    _write_atomic(
        stage / CHECKPOINT_META,
        json.dumps(
            {**asdict(meta), "schema": SCHEMA},
            ensure_ascii=False,
            indent=2,
        ),
    )
    try:
        # DR-4② / ADD F-3: the save event must be auditable like every other
        # late-write decision.
        from researchclaw.pipeline.repair_trace import record as _trace

        _trace(
            stage,
            phase="entrypoint_checkpoint_saved",
            file="main.py",
            extra={
                "source": meta.source,
                "sha256": meta.sha256[:22],
                "bytes": meta.bytes,
            },
        )
    except Exception:  # noqa: BLE001 - tracing is best-effort
        pass
    return meta


def load(
    stage_dir: str | Path,
    *,
    metric: str = "",
    blueprint: Mapping[str, Any] | None = None,
) -> tuple[str, CheckpointMeta] | None:
    """Return ``(code, meta)`` only when the snapshot still passes everything."""
    stage = Path(stage_dir)
    meta_path = stage / CHECKPOINT_META
    code_path = stage / CHECKPOINT_CODE
    if not meta_path.is_file() or not code_path.is_file():
        return None
    try:
        raw = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(raw, dict) or raw.get("schema") != SCHEMA:
        return None
    try:
        text = code_path.read_text(encoding="utf-8")
    except OSError:
        return None
    if _digest(text) != str(raw.get("sha256") or ""):
        return None
    if entrypoint_issues(text, metric=metric or None):
        return None
    if blueprint is not None and missing_symbols(blueprint, "main.py", text):
        return None
    stored_metric = normalize_metric(str(raw.get("metric") or ""))
    if metric and stored_metric and stored_metric != normalize_metric(metric):
        return None
    return text, CheckpointMeta(
        sha256=str(raw.get("sha256") or ""),
        bytes=int(raw.get("bytes") or 0),
        source=str(raw.get("source") or ""),
        saved_at=str(raw.get("saved_at") or ""),
        metric=stored_metric,
    )


def restore(
    stage_dir: str | Path,
    files: dict[str, str],
    *,
    metric: str,
    blueprint: Mapping[str, Any] | None = None,
) -> tuple[bool, str]:
    """Restore the snapshot into ``files`` and ``experiment/main.py`` once.

    Returns ``(True, "restored")`` or ``(False, reason)``.  The candidate must
    introduce no new contract problem relative to the current files, so a stale
    snapshot cannot overwrite a better current version.
    """
    # P-342 (ADD F-5): when a blueprint is available the snapshot must satisfy
    # its declared ``main.py`` symbols outright — a snapshot that is missing
    # them cannot satisfy I-2, even when the current copy is equally broken.
    loaded = load(stage_dir, metric=metric, blueprint=blueprint)
    if loaded is None:
        return False, "no_checkpoint"
    snapshot, _meta = loaded
    candidate = {**files, "main.py": snapshot}
    problems = contract_delta_problems(files, candidate, blueprint, metric)
    if problems:
        return False, "; ".join(problems[:3])

    files["main.py"] = snapshot
    exp_dir = Path(stage_dir) / "experiment"
    exp_dir.mkdir(parents=True, exist_ok=True)
    try:
        _write_atomic(exp_dir / "main.py", snapshot)
    except OSError as exc:  # noqa: BLE001 - caller records the reason
        return False, f"write_failed: {exc}"
    return True, "restored"
