"""Deploy manifest and code identity (P-285).

A run used to record only its config and stage outputs; nothing tied the
artefacts to the code that produced them.  ``deploy_manifest.json`` is
written once at run start with:

* code identity — package version, commit, git tree hash, ``code_version``
* config digest (never the config body: it can contain API keys)
* model ids
* the deployed archive digest when ``ARC_DEPLOY_ARCHIVE`` is set

Resuming a run whose manifest names a different ``code_version`` is refused:
mixing two generators in one run is exactly the non-reproducible case
D-285-2 forbids.  Runs created before this module get ``"legacy": true`` and
are never retroactively judged.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import sys
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from researchclaw.pipeline.step_journal import code_version, git_commit, git_tree_hash

MANIFEST_NAME = "deploy_manifest.json"
SCHEMA_VERSION = 1


class CodeVersionMismatch(RuntimeError):
    """The run was produced by a different generator than the current one."""

    def __init__(self, *, stored: str, current: str) -> None:
        self.stored = stored
        self.current = current
        super().__init__(
            f"code_version changed since this run started: {stored} -> "
            f"{current}; refusing to resume a mixed-generator run"
        )


def manifest_path(run_dir: str | Path) -> Path:
    return Path(run_dir) / MANIFEST_NAME


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _config_digest(run_dir: Path, config: Any) -> str:
    snapshot = run_dir / "config.yaml"
    if snapshot.is_file():
        try:
            return _sha256_bytes(snapshot.read_bytes())
        except OSError:
            pass
    try:
        if is_dataclass(config):
            payload = json.dumps(asdict(config), sort_keys=True, default=str)
        else:
            payload = repr(config)
    except Exception:  # noqa: BLE001 - hashing must never break startup
        payload = repr(config)
    return _sha256_bytes(payload.encode("utf-8"))


def _models(config: Any) -> dict[str, Any]:
    llm = getattr(config, "llm", None)
    if llm is None:
        return {}
    fallback = getattr(llm, "fallback_models", None)
    return {
        "provider": str(getattr(llm, "provider", "") or ""),
        "primary": str(getattr(llm, "primary_model", "") or ""),
        "reviewer": str(getattr(llm, "reviewer_model", "") or ""),
        "fallback": list(fallback or ()) if isinstance(fallback, (list, tuple)) else [],
    }


def _archive() -> dict[str, Any] | None:
    raw = os.environ.get("ARC_DEPLOY_ARCHIVE", "").strip()
    if not raw:
        return None
    path = Path(raw)
    info: dict[str, Any] = {"path": raw, "name": path.name, "sha256": None}
    try:
        info["sha256"] = _sha256_bytes(path.read_bytes())
        info["bytes"] = path.stat().st_size
    except OSError:
        pass
    return info


def _looks_historical(run_dir: Path) -> bool:
    """True when the run already has stage artefacts but no manifest."""
    if (run_dir / "checkpoint.json").is_file():
        return True
    return any(
        child.is_dir() and child.name.startswith("stage-")
        for child in run_dir.iterdir()
    ) if run_dir.is_dir() else False


def build_manifest(
    run_dir: str | Path,
    config: Any,
    *,
    legacy: bool = False,
    from_stage: int | None = None,
) -> dict[str, Any]:
    root = Path(run_dir)
    version = code_version()
    return {
        "schema_version": SCHEMA_VERSION,
        "created_at": _now(),
        "legacy": bool(legacy),
        "run": {
            "run_id": root.name,
            "from_stage": int(from_stage) if from_stage is not None else None,
        },
        "code": {
            "version": _package_version(),
            "commit": git_commit(),
            "tree_hash": git_tree_hash(),
            "code_version": version,
        },
        "config_hash": _config_digest(root, config),
        "models": _models(config),
        "archive": _archive(),
        "runtime": {
            "python": platform.python_version(),
            "implementation": platform.python_implementation(),
            "platform": platform.platform(),
            "executable": sys.executable,
        },
    }


def _package_version() -> str:
    try:
        from researchclaw import __version__

        return str(__version__)
    except Exception:  # noqa: BLE001 - version is informational only
        return "0"


def read_manifest(run_dir: str | Path) -> dict[str, Any] | None:
    path = manifest_path(run_dir)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def write_manifest(run_dir: str | Path, manifest: dict[str, Any]) -> Path:
    path = manifest_path(run_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return path


def ensure_manifest(
    run_dir: str | Path,
    config: Any,
    *,
    resume: bool,
    from_stage: int | None = None,
) -> dict[str, Any]:
    """Write the manifest once; refuse a resume from different code.

    ``resume`` is true when the caller is not starting from stage 1.  A run
    that predates this module is recorded as ``legacy`` (D-285-5) and keeps
    running, because its original code identity cannot be recovered.
    """
    existing = read_manifest(run_dir)
    if existing is not None:
        if resume:
            stored = str((existing.get("code") or {}).get("code_version") or "")
            current = code_version()
            if stored and stored != current:
                raise CodeVersionMismatch(stored=stored, current=current)
        return existing
    manifest = build_manifest(
        run_dir,
        config,
        legacy=_looks_historical(Path(run_dir)),
        from_stage=from_stage,
    )
    write_manifest(run_dir, manifest)
    return manifest
