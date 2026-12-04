"""Paper version registry (P-276).

Every completed paper stage (17/19/20/22) appends a version directory
``run_dir/paper_versions/vNNNN/`` containing the paper content, a SHA256
manifest and provenance metadata.  Versions are append-only: rollback copies
an old version back to ``run_dir/paper.md`` and never touches history.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PAPER_VERSION_DIR = "paper_versions"
_VERSION_RE = re.compile(r"^v(\d{4,})$")

# Canonical paper artifacts, most-final first.
PAPER_FILE_PRIORITY: tuple[str, ...] = (
    "paper_final_verified.md",
    "paper_final.md",
    "paper_revised.md",
    "paper_draft.md",
    "paper_final_latex.md",
    "paper.tex",
)


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _version_dirs(run_dir: Path) -> list[tuple[int, Path]]:
    root = Path(run_dir) / PAPER_VERSION_DIR
    found: list[tuple[int, Path]] = []
    if not root.is_dir():
        return found
    for path in root.iterdir():
        if not path.is_dir():
            continue
        match = _VERSION_RE.match(path.name)
        if match:
            found.append((int(match.group(1)), path))
    return sorted(found, key=lambda item: item[0])


def latest_manifest(run_dir: Path) -> dict[str, Any] | None:
    versions = _version_dirs(run_dir)
    if not versions:
        return None
    path = versions[-1][1] / "manifest.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _paper_files(stage_dir: Path) -> list[Path]:
    return [
        stage_dir / name
        for name in PAPER_FILE_PRIORITY
        if (stage_dir / name).is_file()
    ]


def register_version(
    run_dir: Path,
    *,
    source_stage: int,
    stage_dir: Path | None = None,
    parent: int | None = None,
) -> dict[str, Any] | None:
    """D-276-1/2: register the paper produced by *source_stage*.

    Returns the manifest, ``{"duplicate": True, ...}`` when the primary content
    is unchanged, or ``None`` when the stage produced no paper file.
    """
    run_dir = Path(run_dir)
    stage_dir = Path(stage_dir) if stage_dir is not None else (
        run_dir / f"stage-{int(source_stage):02d}"
    )
    papers = _paper_files(stage_dir)
    if not papers:
        return None

    primary = papers[0]
    primary_digest = _sha256_file(primary)
    previous = latest_manifest(run_dir)
    if previous is not None and previous.get("primary_sha256") == primary_digest:
        return {**previous, "duplicate": True}

    version = int(previous.get("version", 0)) + 1 if previous else 1
    version_dir = run_dir / PAPER_VERSION_DIR / f"v{version:04d}"
    version_dir.mkdir(parents=True, exist_ok=True)

    files: dict[str, str] = {}
    for paper in papers:
        target = version_dir / paper.name
        shutil.copy2(paper, target)
        files[paper.name] = _sha256_file(target)

    paper_md = version_dir / "paper.md"
    shutil.copy2(primary, paper_md)
    files["paper.md"] = _sha256_file(paper_md)

    created = _utcnow()
    manifest = {
        "schema_version": 1,
        "version": version,
        "version_name": f"v{version:04d}",
        "source_stage": int(source_stage),
        "parent": parent if parent is not None else (
            int(previous["version"]) if previous and "version" in previous else None
        ),
        "primary_file": primary.name,
        "primary_sha256": primary_digest,
        "files": files,
        "created": created,
    }
    try:
        source_path = str(primary.relative_to(run_dir))
    except ValueError:
        source_path = str(primary)
    meta = {
        "version": version,
        "source_stage": int(source_stage),
        "parent": manifest["parent"],
        "created": created,
        "source_path": source_path.replace("\\", "/"),
    }
    (version_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (version_dir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


def register_after_stage(run_dir: Path, stage: object) -> dict[str, Any] | None:
    """Hook used by the runner after Stage 17/19/20/22 completes."""
    return register_version(run_dir, source_stage=int(stage))  # type: ignore[arg-type]


def list_versions(run_dir: Path) -> list[dict[str, Any]]:
    """Return manifest + meta rows for every version, oldest first."""
    rows: list[dict[str, Any]] = []
    for version, directory in _version_dirs(run_dir):
        try:
            manifest = json.loads(
                (directory / "manifest.json").read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(manifest, dict):
            continue
        try:
            meta = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            meta = {}
        rows.append(
            {
                "version": int(manifest.get("version", version)),
                "source_stage": manifest.get("source_stage"),
                "parent": manifest.get("parent"),
                "created": meta.get("created") or manifest.get("created"),
                "files": sorted((manifest.get("files") or {}).keys()),
                "path": str(directory),
            }
        )
    return rows


def _read_version_paper(directory: Path) -> str:
    path = directory / "paper.md"
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def diff_versions(run_dir: Path, v1: int, v2: int) -> str:
    """D-276-3: unified diff between two versions' ``paper.md``."""
    versions = {version: directory for version, directory in _version_dirs(run_dir)}
    if v1 not in versions or v2 not in versions:
        raise FileNotFoundError(f"paper version not found: v{v1:04d} / v{v2:04d}")
    before = _read_version_paper(versions[v1]).splitlines()
    after = _read_version_paper(versions[v2]).splitlines()
    return "\n".join(
        difflib.unified_diff(
            before,
            after,
            fromfile=f"v{v1:04d}",
            tofile=f"v{v2:04d}",
            lineterm="",
        )
    )


def rollback(run_dir: Path, version: int, *, dry_run: bool = False) -> Path | None:
    """D-276-3: copy an old version back to ``run_dir/paper.md``.

    History under ``paper_versions/`` is never modified.
    """
    versions = {number: directory for number, directory in _version_dirs(run_dir)}
    directory = versions.get(int(version))
    if directory is None:
        return None
    source = directory / "paper.md"
    if not source.is_file():
        return None
    target = Path(run_dir) / "paper.md"
    if dry_run:
        return target
    shutil.copy2(source, target)
    return target
