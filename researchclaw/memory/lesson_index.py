"""P-347 U-1: structured cross-run lesson index (B-40).

The pipeline already writes one JSONL line per Stage 10 failure into
``<run>/evolution/lessons.jsonl``.  That store is per-run and the reader
(``_cross_run_contract_rules``) used to take the last five free-text lines
from every sibling run, with no project or topic isolation.

This module keeps a project-scoped index:

    <store_dir>/lessons/<project_key>.jsonl

Keys are ``project + topic + stage + gate + error signature``.  Recall is a
pure, deterministic function over that file (no LLM, no embeddings); the
injected block carries only text and identifiers, never generated code.

Design: spec/arc-cross-run-memory/DESIGN.md §5.1
Plan:   spec/arc-cross-run-memory/IMPLEMENTATION.md §3.1
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Sequence

from researchclaw.memory.decay import time_decay_weight
from researchclaw.runtime.filelock import exclusive_lock

logger = logging.getLogger(__name__)

SCHEMA = "lesson-index/v1"
MODES = ("off", "project", "project_topic")
DEFAULT_STORE_DIR = ".researchclaw/memory"
MODE_ENV = "ARC_CROSS_RUN_MEMORY"
STORE_ENV = "ARC_MEMORY_DIR"
PROJECT_ENV = "ARC_PROJECT_KEY"
_MAX_RUN_IDS = 20
_MAX_DESCRIPTION = 300

_PATH_RE = re.compile(r"(?:[A-Za-z]:)?[\\/][^\s:]+")
_HEX_RE = re.compile(r"\b(?:[0-9a-f]{8,}|(?=[0-9a-f]*\d)[0-9a-f]{6,})\b")
_NUM_RE = re.compile(r"\b\d+\b")
_WS_RE = re.compile(r"\s+")


# ---------------------------------------------------------------------------
# Configuration / key derivation (pure helpers)
# ---------------------------------------------------------------------------
def _read_config(run_dir: Path | None) -> dict:
    if run_dir is None:
        return {}
    try:
        import yaml
    except Exception:  # noqa: BLE001 - optional dependency at import time
        return {}
    try:
        data = yaml.safe_load((Path(run_dir) / "config.yaml").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def memory_mode(run_dir: Path | None = None) -> str:
    """Return ``off`` / ``project`` / ``project_topic``.

    Priority: env :data:`MODE_ENV` > run ``config.yaml`` ``memory.cross_run_lessons``
    > ``project_topic`` (strictest default).
    """
    raw = os.environ.get(MODE_ENV, "").strip().lower()
    if raw:
        return raw if raw in MODES else "project_topic"
    cfg = _read_config(run_dir).get("memory") or {}
    raw = str(cfg.get("cross_run_lessons", "")).strip().lower()
    return raw if raw in MODES else "project_topic"


def memory_store_dir(run_dir: Path | None = None) -> Path:
    """Resolve the memory root for a run.

    Absolute ``ARC_MEMORY_DIR`` / ``memory.store_dir`` wins; a relative value
    is anchored at the artifacts root (``run_dir.parent``) so every sibling
    run of one station shares the same index.  This is the cross-run seam.
    """
    explicit = os.environ.get(STORE_ENV, "").strip()
    if not explicit:
        cfg = _read_config(run_dir).get("memory") or {}
        explicit = str(cfg.get("store_dir", "") or "").strip()
    root = Path(explicit) if explicit else Path(DEFAULT_STORE_DIR)
    if root.is_absolute():
        return root
    base = Path(run_dir).parent if run_dir is not None else Path.cwd()
    return (base / root).resolve()


def project_key(root: Path | str | None = None) -> str:
    """Stable project identity (hard isolation boundary)."""
    explicit = os.environ.get(PROJECT_ENV, "").strip()
    if explicit:
        return hashlib.sha256(explicit.encode("utf-8")).hexdigest()
    base = Path(root) if root is not None else Path.cwd()
    try:
        normalized = base.resolve().as_posix()
    except OSError:
        normalized = str(base)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def topic_key(topic: str) -> str:
    """Normalized topic digest (case and whitespace insensitive)."""
    normalized = _WS_RE.sub(" ", str(topic or "").strip().lower())
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def read_run_topic(run_dir: Path | None) -> str:
    """Best-effort ``research.topic`` from the run's config snapshot."""
    cfg = _read_config(run_dir).get("research") or {}
    return str(cfg.get("topic", "") or "").strip()


def normalize_error(text: str) -> str:
    """Fold volatile fragments so the same defect yields the same signature."""
    value = _PATH_RE.sub("<path>", str(text or ""))
    value = _HEX_RE.sub("<hex>", value)
    value = _NUM_RE.sub("<n>", value)
    return _WS_RE.sub(" ", value).strip().lower()


def error_signature(text: str) -> str:
    return hashlib.sha256(normalize_error(text).encode("utf-8")).hexdigest()


def lesson_id_for(
    project: str,
    topic: str,
    stage_num: int,
    gate: str,
    sig: str,
    symbol: str,
    files: Sequence[str],
) -> str:
    raw = "|".join(
        [
            str(project),
            str(topic),
            str(int(stage_num)),
            str(gate or ""),
            str(sig or ""),
            str(symbol or ""),
            ",".join(str(f) for f in files),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class LessonRecord:
    lesson_id: str
    project_key: str
    topic_key: str
    stage_num: int
    gate: str
    error_code: str
    error_sig: str
    files: tuple[str, ...]
    symbol: str
    repair_action: str
    description: str
    outcome: str = "unknown"
    occurrences: int = 1
    first_seen: str = ""
    last_seen: str = ""
    run_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["files"] = list(self.files)
        data["run_ids"] = list(self.run_ids)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "LessonRecord":
        files = data.get("files")
        runs = data.get("run_ids")
        return cls(
            lesson_id=str(data.get("lesson_id", "")),
            project_key=str(data.get("project_key", "")),
            topic_key=str(data.get("topic_key", "")),
            stage_num=int(data.get("stage_num", 0) or 0),
            gate=str(data.get("gate", "")),
            error_code=str(data.get("error_code", "")),
            error_sig=str(data.get("error_sig", "")),
            files=tuple(str(f) for f in files) if isinstance(files, list) else (),
            symbol=str(data.get("symbol", "")),
            repair_action=str(data.get("repair_action", "")),
            description=str(data.get("description", ""))[:_MAX_DESCRIPTION],
            outcome=str(data.get("outcome", "unknown") or "unknown"),
            occurrences=int(data.get("occurrences", 1) or 1),
            first_seen=str(data.get("first_seen", "")),
            last_seen=str(data.get("last_seen", "")),
            run_ids=tuple(str(r) for r in runs) if isinstance(runs, list) else (),
        )

    def with_occurrence(self, *, run_id: str, now: str) -> "LessonRecord":
        runs = tuple(dict.fromkeys((*self.run_ids, run_id)))[-_MAX_RUN_IDS:]
        outcome = (
            "recurred"
            if self.outcome in ("unknown", "resolved", "")
            else self.outcome
        )
        return replace(
            self,
            occurrences=max(1, self.occurrences) + 1,
            last_seen=now,
            run_ids=runs,
            outcome=outcome,
        )


@dataclass(frozen=True)
class RecallHit:
    record: LessonRecord
    score: float
    reasons: tuple[str, ...]


# ---------------------------------------------------------------------------
# Index
# ---------------------------------------------------------------------------
class LessonIndex:
    """Project-scoped JSONL index with deterministic recall."""

    def __init__(
        self,
        store_dir: Path | str,
        *,
        mode: str = "project_topic",
        half_life_days: int = 90,
    ) -> None:
        self.root = Path(store_dir)
        self.mode = mode if mode in MODES else "project_topic"
        self.half_life_days = int(half_life_days)
        self.lessons_dir = self.root / "lessons"

    # -- storage ---------------------------------------------------------
    def path_for(self, project: str) -> Path:
        return self.lessons_dir / f"{project}.jsonl"

    def _load(self, project: str) -> list[LessonRecord]:
        path = self.path_for(project)
        if not path.exists():
            return []
        records: list[LessonRecord] = []
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        for line in lines:
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                logger.debug("lesson_index: corrupt line skipped")
                continue
            if isinstance(payload, dict):
                try:
                    records.append(LessonRecord.from_dict(payload))
                except (TypeError, ValueError):
                    logger.debug("lesson_index: malformed record skipped")
        return records

    def _write(self, project: str, records: Iterable[LessonRecord]) -> None:
        path = self.path_for(project)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        body = "".join(
            json.dumps(record.to_dict(), ensure_ascii=False) + "\n"
            for record in records
        )
        tmp.write_text(body, encoding="utf-8")
        os.replace(tmp, path)

    def upsert(self, record: LessonRecord) -> LessonRecord:
        if self.mode == "off" or not record.project_key:
            return record
        now = _now_iso()
        lesson_id = record.lesson_id or lesson_id_for(
            record.project_key,
            record.topic_key,
            record.stage_num,
            record.gate,
            record.error_sig,
            record.symbol,
            record.files,
        )
        incoming = replace(
            record,
            lesson_id=lesson_id,
            first_seen=record.first_seen or now,
            last_seen=record.last_seen or now,
            description=record.description[:_MAX_DESCRIPTION],
        )
        lock = self.root / ".lessons.lock"
        with exclusive_lock(lock):
            records = self._load(record.project_key)
            for index, existing in enumerate(records):
                if existing.lesson_id != lesson_id:
                    continue
                run_id = incoming.run_ids[0] if incoming.run_ids else ""
                merged = existing.with_occurrence(run_id=run_id, now=now)
                if incoming.description:
                    merged = replace(merged, description=incoming.description)
                if incoming.outcome not in ("", "unknown"):
                    merged = replace(merged, outcome=incoming.outcome)
                records[index] = merged
                self._write(record.project_key, records)
                return merged
            records.append(incoming)
            self._write(record.project_key, records)
            return incoming

    def mark_outcome(self, project: str, lesson_id: str, outcome: str) -> bool:
        if self.mode == "off" or not project or not lesson_id:
            return False
        with exclusive_lock(self.root / ".lessons.lock"):
            records = self._load(project)
            for index, record in enumerate(records):
                if record.lesson_id == lesson_id:
                    records[index] = replace(record, outcome=outcome)
                    self._write(project, records)
                    return True
        return False

    # -- recall ----------------------------------------------------------
    def recall(
        self,
        *,
        project_key: str,
        topic_key: str,
        stage_num: int,
        gate: str = "",
        error_code: str = "",
        files: Sequence[str] = (),
        limit: int = 5,
        budget_chars: int = 800,
    ) -> list[RecallHit]:
        if self.mode == "off" or not project_key:
            return []
        if self.mode == "project_topic" and not topic_key:
            return []
        scored: list[RecallHit] = []
        for record in self._load(project_key):
            if record.stage_num != int(stage_num):
                continue
            if record.outcome == "ineffective":
                continue
            hit = self._score(record, topic_key, gate, error_code, files)
            if hit is not None:
                scored.append(hit)
        scored.sort(key=lambda hit: (hit.score, hit.record.last_seen), reverse=True)
        return _apply_budget(scored, limit=limit, budget_chars=budget_chars)

    def _score(
        self,
        record: LessonRecord,
        topic: str,
        gate: str,
        error_code: str,
        files: Sequence[str],
    ) -> RecallHit | None:
        reasons: list[str] = []
        score = 0.0
        if topic and record.topic_key == topic:
            score += 3.0
            reasons.append("topic")
        if error_code and record.error_code == error_code:
            score += 3.0
            reasons.append("signature")
        if gate and record.gate == gate:
            score += 2.0
            reasons.append("gate")
        overlap = min(2, len(set(files) & set(record.files)))
        if overlap:
            score += float(overlap)
            reasons.append("files")
        decay = _decay_weight(record.last_seen, self.half_life_days)
        score += decay
        if decay:
            reasons.append("decay")
        if not reasons:
            return None
        return RecallHit(record=record, score=round(score, 4), reasons=tuple(reasons))


def _decay_weight(timestamp: str, half_life_days: int) -> float:
    try:
        created = datetime.fromisoformat(str(timestamp))
    except (TypeError, ValueError):
        return 0.5
    try:
        return float(time_decay_weight(created, half_life_days=half_life_days))
    except (TypeError, ValueError):
        return 0.5


def _apply_budget(
    hits: list[RecallHit], *, limit: int, budget_chars: int
) -> list[RecallHit]:
    cap = max(1, int(limit))
    budget = max(0, int(budget_chars))
    selected: list[RecallHit] = []
    used = 0
    for hit in hits:
        if len(selected) >= cap:
            break
        cost = len(_render_line(hit)) + 1
        if used + cost > budget and selected:
            break
        selected.append(hit)
        used += cost
    return selected


def _render_line(hit: RecallHit) -> str:
    record = hit.record
    label = record.gate or "lesson"
    if record.error_code:
        label = f"{label}/{record.error_code}"
    files = ", ".join(record.files[:3])
    suffix = f" ({files})" if files else ""
    repair = f" repair={record.repair_action}" if record.repair_action else ""
    return (
        f"- [{label}] {record.description[:160]}{suffix}{repair} "
        f"id={record.lesson_id}"
    )


def render_recall_block(hits: Sequence[RecallHit], *, budget_chars: int = 800) -> str:
    """Render recall hits within a hard character budget; never code fences."""
    if not hits:
        return ""
    header = "## Recalled Stage 10 lessons (same project/topic)\n"
    budget = max(0, int(budget_chars))
    if len(header) >= budget:
        return ""
    out = [header]
    used = len(header)
    for hit in hits:
        line = _render_line(hit)
        cost = len(line) + 1
        if used + cost > budget:
            remaining = budget - used
            if remaining > 16:
                out.append(line[: remaining - 1] + "\n")
            break
        out.append(line + "\n")
        used += cost
    return "".join(out)


def index_for_run(run_dir: Path | str | None) -> LessonIndex | None:
    """Build the index for a run, or ``None`` when memory is off."""
    if run_dir is None:
        return None
    mode = memory_mode(Path(run_dir))
    if mode == "off":
        return None
    cfg = _read_config(Path(run_dir)).get("memory") or {}
    half_life = int(cfg.get("decay_half_life_days", 90) or 90)
    return LessonIndex(
        memory_store_dir(Path(run_dir)), mode=mode, half_life_days=half_life
    )


def recall_for_run(
    run_dir: Path | str | None,
    *,
    stage_num: int,
    gate: str = "",
    error_code: str = "",
    files: Sequence[str] = (),
    limit: int = 5,
    budget_chars: int = 800,
) -> list[RecallHit]:
    """Convenience wrapper: recall for a run's project/topic."""
    if run_dir is None:
        return []
    run_path = Path(run_dir)
    index = index_for_run(run_path)
    if index is None:
        return []
    return index.recall(
        project_key=project_key(run_path.parent),
        topic_key=topic_key(read_run_topic(run_path)),
        stage_num=stage_num,
        gate=gate,
        error_code=error_code,
        files=files,
        limit=limit,
        budget_chars=budget_chars,
    )
