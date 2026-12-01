"""Content-hash write grants (P-256 / R-253c, D-W6-5).

Before a batch of generated files is written, the grant records the allowed
relative paths and their intended ``sha256``.  ``write_granted`` refuses a
path outside the grant root or content whose hash differs from the recorded
one, and appends a ``grant_denied`` record.  ``verify_grant`` re-hashes the
recorded files after the write batch (Frame W6 tail item: write-path + content
integrity without a second state machine).
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping

GRANT_NAME = "write_grant.json"
DENIED_NAME = "grant_denied.jsonl"
GRANT_SCHEMA = "write-grant/v1"


class GrantDenied(RuntimeError):
    """A write was rejected by the grant (path or content hash)."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def content_sha256(data: str | bytes) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    return hashlib.sha256(raw).hexdigest()


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def relative_path(root: str | Path, path: str | Path) -> str:
    """Return *path* relative to *root*; deny absolute/traversal escapes."""
    base = Path(root).resolve()
    target = Path(path).resolve()
    try:
        return target.relative_to(base).as_posix()
    except ValueError as exc:
        raise GrantDenied(
            "path_outside_root", f"{target} is not under {base}"
        ) from exc


def _grant_path(stage_dir: str | Path) -> Path:
    return Path(stage_dir) / GRANT_NAME


def read_grant(stage_dir: str | Path) -> dict:
    path = _grant_path(stage_dir)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.stem}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def record_denied(
    stage_dir: str | Path,
    *,
    path: str,
    code: str,
    detail: str = "",
    attempt: int | None = None,
) -> None:
    """Append one ``grant_denied`` record; never raises."""
    target = Path(stage_dir) / DENIED_NAME
    row = {
        "ts": _utcnow(),
        "path": str(path),
        "code": str(code),
        "detail": str(detail)[:500],
    }
    if attempt is not None:
        row["attempt"] = int(attempt)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


def write_grant(
    stage_dir: str | Path,
    root: str | Path,
    files: Mapping[str, str] | Iterable[str],
    *,
    attempt: int | None = None,
) -> dict:
    """Record allowed paths + content hashes **before** the write batch."""
    if isinstance(files, Mapping):
        entries = {
            relative_path(root, Path(root) / name): content_sha256(code)
            for name, code in files.items()
        }
    else:
        entries = {
            relative_path(root, Path(root) / name): ""
            for name in files
        }
    payload = {
        "schema": GRANT_SCHEMA,
        "generated_at": _utcnow(),
        "root": str(Path(root)),
        "files": entries,
    }
    if attempt is not None:
        payload["attempt"] = int(attempt)
    _write_atomic(_grant_path(stage_dir), payload)
    return payload


def write_granted(
    path: str | Path,
    text: str,
    *,
    root: str | Path,
    grant: Mapping,
    stage_dir: str | Path,
    attempt: int | None = None,
) -> Path:
    """Write one file only when the grant allows the path and the hash."""
    rel = relative_path(root, path)
    files = grant.get("files") if isinstance(grant, Mapping) else None
    if not isinstance(files, Mapping) or rel not in files:
        record_denied(
            stage_dir, path=rel, code="path_not_granted",
            detail="path missing from write grant", attempt=attempt,
        )
        raise GrantDenied("path_not_granted", rel)
    expected = str(files.get(rel) or "")
    digest = content_sha256(text)
    if expected and expected != digest:
        record_denied(
            stage_dir, path=rel, code="digest_mismatch",
            detail=f"expected {expected[:12]} got {digest[:12]}",
            attempt=attempt,
        )
        raise GrantDenied("digest_mismatch", rel)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return target


def granted_write_files(
    stage_dir: str | Path,
    root: str | Path,
    files: Mapping[str, str],
    *,
    attempt: int | None = None,
) -> list[str]:
    """Refresh the grant for *files* then write every entry.

    Repair batches legitimately change content; each batch is therefore
    preceded by a fresh grant (the D-W6-5 "record before write" rule).
    """
    grant = write_grant(stage_dir, root, files, attempt=attempt)
    seen: set[str] = set()
    for name, code in files.items():
        rel = relative_path(root, Path(root) / name)
        if rel in seen:
            continue
        seen.add(rel)
        write_granted(
            Path(root) / name, code, root=root, grant=grant,
            stage_dir=stage_dir, attempt=attempt,
        )
    return sorted(seen)


def verify_grant(stage_dir: str | Path, root: str | Path) -> dict:
    """Re-hash every granted file; record ``grant_denied`` on any drift."""
    grant = read_grant(stage_dir)
    files = grant.get("files") if isinstance(grant.get("files"), dict) else {}
    mismatches: list[dict] = []
    missing: list[str] = []
    for rel, expected in sorted(files.items()):
        target = Path(root) / rel
        if not target.is_file():
            missing.append(rel)
            continue
        try:
            actual = content_sha256(target.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            missing.append(rel)
            continue
        if expected and actual != expected:
            mismatches.append({
                "path": rel, "expected": expected, "actual": actual,
            })
    for rel in missing:
        record_denied(
            stage_dir, path=rel, code="grant_file_missing",
            detail="granted file is missing on disk",
        )
    for item in mismatches:
        record_denied(
            stage_dir, path=item["path"], code="grant_digest_drift",
            detail=f"expected {item['expected'][:12]} "
                   f"got {item['actual'][:12]}",
        )
    return {
        "ok": not missing and not mismatches,
        "granted": len(files),
        "missing": missing,
        "mismatches": mismatches,
    }
