"""P-347 U-2: stage-level snapshots with explicit restore (B-40).

``checkpoint.json`` only advances when a stage finishes, and stage-directory
versioning (``stage-NN_vN``) today only runs on the PIVOT/REFINE path — so a
failed Stage 10 re-entry overwrites the previous attempt with no way back.

This module snapshots a whitelisted stage directory before re-entry:

    stage-10  →  stage-10_v<k>/ + snapshot_meta.json

and restores a chosen version via an explicit CLI flag
(``run --restore-snapshot CODE_GENERATION:2``).  Restores are non-destructive:
the current directory is itself snapshotted (``pre_restore``) first, and the
selected snapshot is never deleted.

Restore deliberately does NOT run gates — the next pipeline pass re-judges
everything.  It also does not touch ``deploy_manifest.json``: a resumed run
whose code changed is still refused by the code-version guard on purpose.

Design: spec/arc-cross-run-memory/DESIGN.md §5.2
Plan:   spec/arc-cross-run-memory/IMPLEMENTATION.md §3.2
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from researchclaw.pipeline.stages import Stage

logger = logging.getLogger(__name__)

SCHEMA = "stage-snapshot/v1"
META_NAME = "snapshot_meta.json"
RESTORE_EVENTS = "restore_events.jsonl"

#: v0 whitelist — only stages with a real re-entry cost get snapshots.
SNAPSHOT_STAGES: tuple[Stage, ...] = (Stage.CODE_GENERATION,)

_REASONS = ("pre_rerun", "pre_restore", "manual")


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class SnapshotInfo:
    stage_num: int
    version: int
    path: Path
    reason: str
    created_at: str
    was_completed: bool
    verdict_status: str
    files_sha256: dict[str, str]

    def to_dict(self) -> dict[str, object]:
        return {
            "schema": SCHEMA,
            "stage": self.stage_num,
            "version": self.version,
            "reason": self.reason,
            "created_at": self.created_at,
            "was_completed": self.was_completed,
            "verdict_status": self.verdict_status,
            "files_sha256": dict(self.files_sha256),
        }


def _stage_dir(run_dir: Path, stage: Stage) -> Path:
    return Path(run_dir) / f"stage-{int(stage):02d}"


def _snapshot_dirs(run_dir: Path, stage: Stage) -> list[tuple[int, Path]]:
    prefix = f"stage-{int(stage):02d}_v"
    out: list[tuple[int, Path]] = []
    for child in Path(run_dir).glob(f"{prefix}*"):
        suffix = child.name[len(prefix):]
        if not suffix.isdigit():
            continue
        out.append((int(suffix), child))
    out.sort()
    return out


def _read_verdict_status(stage_dir: Path) -> str:
    path = stage_dir / "stage_verdict.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    return str(payload.get("status", "")) if isinstance(payload, dict) else ""


def _was_completed(run_dir: Path, stage: Stage) -> bool:
    path = Path(run_dir) / "checkpoint.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(payload, dict):
        return False
    try:
        last = int(payload.get("last_completed_stage", 0) or 0)
    except (TypeError, ValueError):
        return False
    return last >= int(stage)


def _hash_top_level_files(directory: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for child in sorted(directory.iterdir()):
        if not child.is_file():
            continue
        try:
            digest = hashlib.sha256(child.read_bytes()).hexdigest()
        except OSError:
            continue
        out[child.name] = f"sha256:{digest}"
    return out


def _parse_meta(snapshot_dir: Path) -> SnapshotInfo | None:
    try:
        payload = json.loads((snapshot_dir / META_NAME).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
        return None
    try:
        return SnapshotInfo(
            stage_num=int(payload.get("stage", 0) or 0),
            version=int(payload.get("version", 0) or 0),
            path=snapshot_dir,
            reason=str(payload.get("reason", "")),
            created_at=str(payload.get("created_at", "")),
            was_completed=bool(payload.get("was_completed", False)),
            verdict_status=str(payload.get("verdict_status", "")),
            files_sha256={
                str(k): str(v)
                for k, v in (payload.get("files_sha256") or {}).items()
            },
        )
    except (TypeError, ValueError):
        return None


def _next_version(run_dir: Path, stage: Stage) -> int:
    existing = _snapshot_dirs(run_dir, stage)
    return (existing[-1][0] + 1) if existing else 1


def _prune_pre_rerun(run_dir: Path, stage: Stage, keep: int) -> None:
    if keep <= 0:
        return
    pre = [
        info
        for _, path in _snapshot_dirs(run_dir, stage)
        if (info := _parse_meta(path)) is not None and info.reason == "pre_rerun"
    ]
    for stale in pre[:-keep] if len(pre) > keep else []:
        shutil.rmtree(stale.path, ignore_errors=True)


def snapshot_stage(
    run_dir: Path,
    stage: Stage,
    *,
    reason: str,
    keep: int | None = None,
) -> SnapshotInfo | None:
    """Snapshot ``stage-NN`` into ``stage-NN_v<k>``; ``None`` when skipped.

    ``keep`` prunes the oldest ``pre_rerun`` snapshots (metadata-validated
    only); ``keep<=0`` disables ``pre_rerun`` snapshots entirely, while
    ``pre_restore``/``manual`` always run.
    """
    if reason not in _REASONS:
        raise ValueError(f"unknown snapshot reason: {reason!r}")
    if reason == "pre_rerun" and keep is not None and keep <= 0:
        return None
    target = _stage_dir(run_dir, stage)
    if not target.is_dir() or not any(target.iterdir()):
        return None
    version = _next_version(run_dir, stage)
    was_completed = _was_completed(run_dir, stage)
    verdict_status = _read_verdict_status(target)
    files_sha256 = _hash_top_level_files(target)
    snapshot_path = target.with_name(f"stage-{int(stage):02d}_v{version}")
    try:
        os.replace(target, snapshot_path)
    except OSError as exc:
        logger.warning("stage snapshot skipped: %s", exc)
        return None
    info = SnapshotInfo(
        stage_num=int(stage),
        version=version,
        path=snapshot_path,
        reason=reason,
        created_at=_utcnow(),
        was_completed=was_completed,
        verdict_status=verdict_status,
        files_sha256=files_sha256,
    )
    meta_path = snapshot_path / META_NAME
    tmp = meta_path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(info.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8"
    )
    os.replace(tmp, meta_path)
    if reason == "pre_rerun" and keep is not None:
        _prune_pre_rerun(run_dir, stage, int(keep))
    return info


def list_snapshots(run_dir: Path, stage: Stage) -> list[SnapshotInfo]:
    out: list[SnapshotInfo] = []
    for _, path in _snapshot_dirs(run_dir, stage):
        info = _parse_meta(path)
        if info is not None:
            out.append(info)
    out.sort(key=lambda item: item.version)
    return out


def _rewrite_checkpoint(run_dir: Path, stage: Stage, *, was_completed: bool) -> None:
    path = Path(run_dir) / "checkpoint.json"
    payload: dict = {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            payload = data
    except (OSError, json.JSONDecodeError):
        payload = {}
    payload.setdefault("run_id", str(payload.get("run_id", "")))
    if was_completed:
        payload["last_completed_stage"] = int(stage)
        payload["last_completed_name"] = stage.name
        payload["timestamp"] = _utcnow()
        for key in ("in_progress_stage", "in_progress_name", "in_progress_at"):
            payload.pop(key, None)
    else:
        payload["in_progress_stage"] = int(stage)
        payload["in_progress_name"] = stage.name
        payload["in_progress_at"] = _utcnow()
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def restore_snapshot(run_dir: Path, stage: Stage, version: int) -> SnapshotInfo:
    """Restore ``stage-NN`` from snapshot ``version`` (non-destructive).

    Raises :class:`ValueError` for an unknown/invalid version and
    :class:`RuntimeError` when the current directory cannot be preserved.
    """
    stage = stage if isinstance(stage, Stage) else Stage(int(stage))
    selected = next(
        (info for info in list_snapshots(run_dir, stage) if info.version == int(version)),
        None,
    )
    if selected is None:
        raise ValueError(
            f"no snapshot v{version} for stage {int(stage)} in {run_dir}"
        )
    target = _stage_dir(run_dir, stage)
    pre_restore_version: int | None = None
    if target.exists() and any(target.iterdir()):
        guard = snapshot_stage(run_dir, stage, reason="pre_restore")
        if guard is None:
            raise RuntimeError(
                f"cannot preserve current {target.name}; restore aborted"
            )
        pre_restore_version = guard.version
    shutil.copytree(selected.path, target)
    try:
        _rewrite_checkpoint(run_dir, stage, was_completed=selected.was_completed)
    except OSError as exc:
        # EH-6: a failed checkpoint rewrite would leave disk and checkpoint
        # disagreeing — undo the restore and keep the original state.
        shutil.rmtree(target, ignore_errors=True)
        if pre_restore_version is not None:
            pre = next(
                (
                    info
                    for info in list_snapshots(run_dir, stage)
                    if info.version == pre_restore_version
                ),
                None,
            )
            if pre is not None:
                os.replace(pre.path, target)
        raise RuntimeError(
            f"checkpoint rewrite failed; restore rolled back: {exc}"
        ) from exc
    try:
        events = Path(run_dir) / RESTORE_EVENTS
        line = json.dumps({
            "ts": _utcnow(),
            "stage": int(stage),
            "version": int(version),
            "was_completed": selected.was_completed,
            "pre_restore_version": pre_restore_version,
        })
        with events.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        logger.debug("restore event append failed", exc_info=True)
    return selected


def parse_snapshot_arg(text: str) -> tuple[Stage, int]:
    """Parse ``STAGE_NAME:VERSION``; raises :class:`ValueError` when invalid."""
    parts = str(text or "").split(":")
    if len(parts) != 2:
        raise ValueError(f"expected STAGE_NAME:VERSION, got {text!r}")
    name, raw_version = parts[0].strip(), parts[1].strip()
    try:
        stage = Stage[name.upper()]
    except KeyError as exc:
        raise ValueError(f"unknown stage name: {name!r}") from exc
    try:
        version = int(raw_version)
    except ValueError as exc:
        raise ValueError(f"version must be an integer, got {raw_version!r}") from exc
    if version <= 0:
        raise ValueError("version must be >= 1")
    return stage, version
