"""Append-only, hash-chained event log (G1a / A1-1, A1-5, A1-6, Q9).

Design authority: ``spec/arc-g1-readiness-research/DESIGN.md`` §2-§5 and
``spec/arc-q5-decision-method/RESEARCH.md`` §8.

Invariants
----------
I-1  ``checkpoint.json`` stays authoritative; the event log is a projection
     that can rebuild it.
I-2  ``seq`` is strictly monotonic per run; ``prev_sha256`` chains every line.
I-3  A durability failure (fsync) is **fatal** and never retried — retrying
     fsync can report success after the kernel dropped the page.
I-4  Payloads carry digests and summaries only, never raw prompts or secrets.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

EVENT_LOG_NAME = "events.jsonl"
SUMMARY_NAME = "events_summary.json"
ZERO_HASH = "0" * 64

DEFAULT_MAX_SEGMENT_BYTES = 8 * 1024 * 1024
DEFAULT_MAX_SEGMENT_EVENTS = 10_000
DEFAULT_MAX_RUN_BYTES = 256 * 1024 * 1024
DEFAULT_MAX_RUN_EVENTS = 200_000

#: 事件类型最小集（DESIGN §2.1）
EVENT_TYPES = frozenset({
    "run.started", "run.completed", "run.failed", "run.paused",
    "stage.started", "stage.completed", "stage.failed", "stage.retried",
    "tool.call", "tool.result", "tool.orphan_call", "llm.call", "llm.result",
    "approval.required", "effect.queued", "effect.started", "effect.done",
    "budget_exhausted",
    "pipeline.summary",
    "event_log_truncated", "event_log_rolled",
})

_KEY_EVENT_TYPES = ("run.started", "run.completed", "run.failed",
                    "stage.failed", "approval.required")


class EventDurabilityError(RuntimeError):
    """fsync / write failure — must abort the run (never retried)."""


class EventQuotaExceeded(RuntimeError):
    """Single-run event volume cap (A1-6) reached."""


class FencingViolation(RuntimeError):
    """A writer used a fencing token lower than one already observed."""


def canonical_json(obj: object) -> str:
    """Deterministic JSON used for both line encoding and payload hashing."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class EventEnvelope:
    """One line of ``events.jsonl`` (DESIGN §2)."""

    seq: int
    ts: str
    run_id: str
    type: str
    prev_sha256: str
    payload_sha256: str
    payload: dict = field(default_factory=dict)
    stage: int | None = None
    attempt: int | None = None
    fencing: int = 0

    def to_dict(self) -> dict:
        return {
            "seq": self.seq,
            "ts": self.ts,
            "run_id": self.run_id,
            "type": self.type,
            "stage": self.stage,
            "attempt": self.attempt,
            "fencing": self.fencing,
            "payload": self.payload,
            "payload_sha256": self.payload_sha256,
            "prev_sha256": self.prev_sha256,
        }

    def to_line(self) -> str:
        return canonical_json(self.to_dict())


def _parse_segment_name(name: str) -> tuple[int, int] | None:
    """``events.<first>-<last>.jsonl[.gz]`` → (first, last)."""
    if not name.startswith("events.") or not name.endswith(".jsonl") and not name.endswith(".jsonl.gz"):
        return None
    stem = name[len("events."):]
    for suffix in (".jsonl.gz", ".jsonl"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    else:
        return None
    parts = stem.split("-")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        return None
    return int(parts[0]), int(parts[1])


class EventLog:
    """Single-writer append-only log with chaining, rolling and retention."""

    def __init__(
        self,
        run_dir: str | Path,
        run_id: str,
        *,
        max_segment_bytes: int = DEFAULT_MAX_SEGMENT_BYTES,
        max_segment_events: int = DEFAULT_MAX_SEGMENT_EVENTS,
        max_run_bytes: int = DEFAULT_MAX_RUN_BYTES,
        max_run_events: int = DEFAULT_MAX_RUN_EVENTS,
        fsync: bool = True,
        fencing: int = 0,
        read_only: bool = False,
    ) -> None:
        self.run_dir = Path(run_dir)
        self.run_id = run_id
        self.max_segment_bytes = max_segment_bytes
        self.max_segment_events = max_segment_events
        self.max_run_bytes = max_run_bytes
        self.max_run_events = max_run_events
        self.fsync = fsync
        self.fencing = fencing
        self.read_only = read_only
        # P-251 review fix (C-14): the floor must include the fencing token
        # recorded on the lease, so a stale writer cannot re-open a log with
        # its own lower token after a takeover.
        self._max_fencing = int(fencing)
        if not read_only:
            try:
                from researchclaw.runtime.lease import read_lease
                lease = read_lease(self.run_dir)
                if lease is not None:
                    self._max_fencing = max(self._max_fencing, lease.fencing)
            except Exception:  # noqa: BLE001 - lease read is best effort
                pass
        self.truncated = False
        if not read_only:
            self.run_dir.mkdir(parents=True, exist_ok=True)
        self._last_seq = 0
        self._last_hash = ZERO_HASH
        self._seg_first = None
        self._seg_count = 0
        self._seg_bytes = 0
        self._total_events = 0
        self._total_bytes = 0
        self._refresh()

    # ------------------------------------------------------------ state

    @property
    def path(self) -> Path:
        return self.run_dir / EVENT_LOG_NAME

    def _segments(self) -> list[tuple[tuple[int, int], Path]]:
        out = []
        for p in self.run_dir.iterdir():
            key = _parse_segment_name(p.name)
            if key is not None:
                out.append((key, p))
        return sorted(out, key=lambda kv: kv[0][0])

    def _refresh(self) -> None:
        """Rebuild counters from disk (crash recovery: last complete line wins)."""
        self._total_events = 0
        self._total_bytes = 0
        segments = self._segments()
        for _key, p in segments:
            self._total_bytes += p.stat().st_size
        good: list[str] = []
        if self.path.exists():
            text = self.path.read_text(encoding="utf-8", errors="replace")
            lines = [ln for ln in text.splitlines() if ln.strip()]
            for ln in lines:
                try:
                    json.loads(ln)
                except json.JSONDecodeError:
                    self.truncated = True
                    break
                good.append(ln)
            if self.truncated:
                # F-1b（P-160）：torn tail 必须截断后再追加，否则后续事件
                # 会被 read_all 的“遇到坏行即停止”永久遮蔽。
                # P-252 review fix (D-20): a read-only projection never
                # rewrites the log — it reports the torn tail instead.
                if not self.read_only:
                    self._truncate_active(good)
            self._seg_count = len(good)
            self._seg_bytes = self.path.stat().st_size
            self._total_bytes += self._seg_bytes
            if good:
                self._last_hash = _sha256(good[-1])
                try:
                    self._last_seq = int(json.loads(good[-1])["seq"])
                except (KeyError, TypeError, ValueError):
                    self._last_seq = len(good)
                self._seg_first = int(json.loads(good[0]).get("seq", 1))
        else:
            self._seg_count = 0
            self._seg_bytes = 0
            self._seg_first = None

        # F-1（P-160）：崩溃可能发生在 os.replace 之后、新 active 写入之前。
        # 此时 active 不存在或为空，但最后一个归档段仍是链尾；必须从它恢复
        # last_seq/last_hash，否则下一次 append 会重用 seq=1 并断链。
        if not good:
            last_line = self._last_archived_line(segments)
            if last_line is not None:
                self._last_hash = _sha256(last_line)
                try:
                    self._last_seq = int(json.loads(last_line)["seq"])
                except (KeyError, TypeError, ValueError) as exc:
                    raise EventDurabilityError(
                        "archived event-log tail has no usable seq") from exc
        # 事件总数按 seq 计（含已轮转段），否则重启后配额会被重置。
        self._total_events = self._last_seq

    def _truncate_active(self, good: list[str]) -> None:
        """Drop a torn tail so later appends stay visible after a crash."""
        target = self.path
        tmp = target.with_name(target.name + ".tmp")
        payload = (("\n".join(good) + "\n") if good else "").encode("utf-8")
        try:
            with open(tmp, "wb") as fh:
                fh.write(payload)
                fh.flush()
                if self.fsync:
                    os.fsync(fh.fileno())
            os.replace(tmp, target)
        except OSError as exc:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise EventDurabilityError(
                "failed to truncate torn event-log tail: %s" % exc) from exc

    @staticmethod
    def _last_archived_line(segments: list[tuple[tuple[int, int], Path]]) -> str | None:
        """Return the last valid JSON line from the newest archived segment.

        Reads at most one segment; gzip is streamed. Falls back to older
        segments only when the newest one has no valid line.
        """
        for _key, path in reversed(segments):
            try:
                if path.suffix == ".gz":
                    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
                        last = None
                        for ln in fh:
                            s = ln.strip()
                            if not s:
                                continue
                            try:
                                json.loads(s)
                            except json.JSONDecodeError:
                                continue
                            last = s
                        if last is not None:
                            return last
                else:
                    last = None
                    for ln in path.read_text(
                            encoding="utf-8", errors="replace").splitlines():
                        s = ln.strip()
                        if not s:
                            continue
                        try:
                            json.loads(s)
                        except json.JSONDecodeError:
                            continue
                        last = s
                    if last is not None:
                        return last
            except OSError:
                continue
        if segments:
            raise EventDurabilityError(
                "event log has archived segments but no valid line to recover from")
        return None

    @property
    def last_seq(self) -> int:
        return self._last_seq

    @property
    def count(self) -> int:
        return self._total_events

    # ------------------------------------------------------------ write

    def _check_quota(self, nbytes: int) -> None:
        if self._total_bytes + nbytes > self.max_run_bytes:
            raise EventQuotaExceeded(
                "event log bytes would exceed cap (%d > %d)"
                % (self._total_bytes + nbytes, self.max_run_bytes))
        if self._total_events + 1 > self.max_run_events:
            raise EventQuotaExceeded(
                "event count would exceed cap (%d > %d)"
                % (self._total_events + 1, self.max_run_events))

    def _roll_if_needed(self, incoming: int) -> None:
        if self._seg_count == 0:
            return
        if (self._seg_bytes + incoming <= self.max_segment_bytes
                and self._seg_count < self.max_segment_events):
            return
        first = self._seg_first if self._seg_first is not None else 1
        last = self._last_seq
        target = self.run_dir / ("events.%d-%d.jsonl" % (first, last))
        os.replace(self.path, target)
        self._seg_count = 0
        self._seg_bytes = 0
        self._seg_first = None

    def append(
        self,
        event_type: str,
        payload: dict | None = None,
        *,
        stage: int | None = None,
        attempt: int | None = None,
        fencing: int | None = None,
        ts: str | None = None,
    ) -> EventEnvelope:
        """Append one event and fsync it. Raises on any durability failure."""
        payload = payload or {}
        incoming_fencing = self.fencing if fencing is None else int(fencing)
        # P-251 (W5): a writer holding an older lease token must not append.
        if incoming_fencing < self._max_fencing:
            raise FencingViolation(
                "fencing token %d is lower than the highest observed %d"
                % (incoming_fencing, self._max_fencing)
            )
        self._max_fencing = max(self._max_fencing, incoming_fencing)
        payload_text = canonical_json(payload)
        env = EventEnvelope(
            seq=self._last_seq + 1,
            ts=ts or _now_iso(),
            run_id=self.run_id,
            type=event_type,
            prev_sha256=self._last_hash,
            payload_sha256=_sha256(payload_text),
            payload=payload,
            stage=stage,
            attempt=attempt,
            fencing=self.fencing if fencing is None else fencing,
        )
        data = (env.to_line() + "\n").encode("utf-8")
        self._check_quota(len(data))
        self._roll_if_needed(len(data))

        try:
            with self.path.open("ab") as fh:
                written = 0
                while written < len(data):
                    written += fh.write(data[written:])
                fh.flush()
                if self.fsync:
                    os.fsync(fh.fileno())
        except OSError as exc:
            raise EventDurabilityError(
                "event log write/fsync failed at seq %d: %s" % (env.seq, exc)) from exc

        self._last_seq = env.seq
        self._last_hash = _sha256(env.to_line())
        self._seg_count += 1
        self._seg_bytes += len(data)
        self._total_events += 1
        self._total_bytes += len(data)
        if self._seg_first is None:
            self._seg_first = env.seq
        return env

    # ------------------------------------------------------------ read

    def _iter_lines(self):
        for _key, p in self._segments():
            if p.suffix == ".gz":
                with gzip.open(p, "rt", encoding="utf-8", errors="replace") as fh:
                    for ln in fh:
                        if ln.strip():
                            yield ln.strip(), p
            else:
                for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
                    if ln.strip():
                        yield ln.strip(), p
        if self.path.exists():
            for ln in self.path.read_text(encoding="utf-8", errors="replace").splitlines():
                if ln.strip():
                    yield ln.strip(), self.path

    def read_all(self) -> list[dict]:
        """All events in order. A torn tail in the active segment is dropped."""
        out: list[dict] = []
        tolerance = 0
        for ln, p in self._iter_lines():
            try:
                out.append(json.loads(ln))
            except json.JSONDecodeError:
                if p == self.path:
                    self.truncated = True
                    break
                tolerance += 1
                if tolerance > 1:
                    raise ValueError("event log corrupted in archived segment: %s" % p)
        return out

    def read_after(self, seq: int) -> list[dict]:
        """Cursor read for Last-Event-ID style replay (A1-2 storage half)."""
        return [e for e in self.read_all() if int(e.get("seq", 0)) > seq]

    def subscribe(
        self,
        *,
        from_seq: int = 0,
        callback: "Callable[[dict], None] | None" = None,
    ) -> "EventSubscription":
        """Open a read-only incremental cursor (P-289).

        The subscriber never writes to the log and a callback failure is
        recorded on the subscription instead of breaking the writer.
        """
        return EventSubscription(self, from_seq=from_seq, callback=callback)

    def verify_chain(self, start_seq: int = 1) -> tuple[bool, str]:
        """Recompute the hash chain and payload digests. Returns (ok, message).

        Three checks per line: seq continuity, the ``prev_sha256`` pointer, and
        the ``payload_sha256`` digest. The digest check closes the tail-line
        hole of pointer-only chains (nothing follows the last line). When
        ``events_summary.json`` is current, its ``chain_tail`` must also match
        the recomputed tail, which closes non-payload field tampering.

        ``start_seq > 1`` verifies an offset chain after ``apply_retention``
        deleted the oldest segment: the first readable event's ``prev_sha256``
        points at a deleted line and is therefore unverifiable, but seq
        continuity, every subsequent pointer and every payload digest are
        still checked. A zero ``prev_sha256`` on an offset start is rejected
        as a forged prefix.
        """
        start = max(1, int(start_seq))
        offset = start > 1
        prev = ZERO_HASH
        expect_seq = start
        events = self.read_all()
        for index, e in enumerate(events):
            if int(e.get("seq", -1)) != expect_seq:
                return False, "seq gap at %r (expected %d)" % (e.get("seq"), expect_seq)
            if offset and index == 0:
                if e.get("prev_sha256") == ZERO_HASH:
                    return False, "offset chain starts with zero prev_sha256"
            elif e.get("prev_sha256") != prev:
                return False, "prev_sha256 mismatch at seq %d" % expect_seq
            payload_digest = _sha256(canonical_json(e.get("payload", {})))
            if e.get("payload_sha256") != payload_digest:
                return False, "payload_sha256 mismatch at seq %d" % expect_seq
            prev = _sha256(canonical_json(e))
            expect_seq += 1
        ok, msg = self._verify_summary_tail(events, prev)
        if not ok:
            return False, msg
        suffix = ", offset from seq %d" % start if offset else ""
        return True, "ok (%d events%s)" % (len(events), suffix)

    def _verify_summary_tail(self, events: list[dict], tail_hash: str) -> tuple[bool, str]:
        """Compare the recomputed tail with the summary when it is current.

        A summary whose ``last_seq`` predates the live log is stale (written by
        an earlier run segment), so tail closure is not applied — otherwise a
        live run would always look tampered.
        """
        p = self.run_dir / SUMMARY_NAME
        if not p.is_file():
            return True, ""
        try:
            summary = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False, "events_summary.json is unreadable"
        if not isinstance(summary, dict):
            return False, "events_summary.json is not an object"
        live_last = int(events[-1].get("seq", 0)) if events else 0
        if int(summary.get("last_seq", 0) or 0) != live_last:
            return True, ""
        if summary.get("chain_tail") != tail_hash:
            return False, "chain_tail mismatch with events_summary.json"
        return True, ""

    # ------------------------------------------------------------ lifecycle

    def apply_retention(
        self,
        retention_days: int = 30,
        archive_days: int = 365,
        now: datetime | None = None,
    ) -> dict:
        """Hot→gzip→delete for **rolled** segments; the active log is never moved."""
        now = now or datetime.now(timezone.utc)
        archived, deleted = [], []
        for _key, p in self._segments():
            age_days = (now - datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc)).days
            if p.suffix == ".gz":
                if age_days > archive_days:
                    p.unlink()
                    deleted.append(p.name)
                continue
            if age_days > retention_days:
                gz = p.with_suffix(".jsonl.gz")
                with p.open("rb") as src, gzip.open(gz, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                p.unlink()
                archived.append(gz.name)
        return {"archived": archived, "deleted": deleted}

    def summary(self) -> dict:
        events = self.read_all()
        segments = []
        for _key, p in self._segments():
            segments.append({
                "file": p.name,
                "first": _key[0],
                "last": _key[1],
                "bytes": p.stat().st_size,
                "digest": _sha256(p.name + ":" + str(p.stat().st_size)),
            })
        head = _sha256(canonical_json(events[0])) if events else ZERO_HASH
        tail = _sha256(canonical_json(events[-1])) if events else ZERO_HASH
        key_events = [{"seq": e["seq"], "type": e["type"]}
                      for e in events if e.get("type") in _KEY_EVENT_TYPES][:50]
        return {
            "run_id": self.run_id,
            "first_seq": events[0]["seq"] if events else 0,
            "last_seq": events[-1]["seq"] if events else 0,
            "count": len(events),
            "chain_head": head,
            "chain_tail": tail,
            "bytes": sum(p.stat().st_size for p in self.run_dir.iterdir()
                         if _parse_segment_name(p.name) or p.name == EVENT_LOG_NAME),
            "segments": segments,
            "key_events": key_events,
        }

    def write_summary(self) -> dict:
        data = self.summary()
        target = self.run_dir / SUMMARY_NAME
        tmp = os.path.join(self.run_dir, SUMMARY_NAME + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(data, indent=2, ensure_ascii=False))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
        return data


def _last_unfinished_stage(events: list[dict]) -> dict | None:
    """Latest ``stage.started`` that has no later ``stage.completed`` for it.

    B-33 L0: recovery must preserve "interrupted" semantics, otherwise a
    corrupt checkpoint silently downgrades ``--resume`` to the next stage and
    skips the stage that was in flight.
    """
    last_start = None
    for event in events:
        if event.get("type") == "stage.started":
            last_start = event
    if last_start is None:
        return None
    stage_no = last_start.get("stage")
    start_seq = int(last_start.get("seq") or 0)
    for event in events:
        if event.get("type") != "stage.completed":
            continue
        if int(event.get("seq") or 0) <= start_seq:
            continue
        if event.get("stage") == stage_no:
            return None
    return last_start


def rebuild_checkpoint(events: list[dict]) -> dict | None:
    """Rebuild a checkpoint payload from the event log (A1-5 / B-33 L0).

    Returns ``None`` when the log has no completed stage. The result mirrors
    ``_write_checkpoint``'s shape so callers can persist it verbatim; when the
    newest ``stage.started`` has no matching completion, ``in_progress_*`` is
    set so ``read_checkpoint`` re-enters that stage instead of skipping it.
    """
    last = None
    for e in events:
        if e.get("type") == "stage.completed":
            last = e
    if last is None:
        return None
    payload = last.get("payload") or {}
    result = {
        "last_completed_stage": int(payload.get("stage", last.get("stage") or 0)),
        "last_completed_name": payload.get("name", ""),
        "run_id": last.get("run_id", ""),
        "timestamp": last.get("ts", ""),
        "recovered": True,
        "recovered_from_seq": int(last.get("seq", 0)),
    }
    unfinished = _last_unfinished_stage(events)
    if unfinished is not None:
        started_payload = unfinished.get("payload") or {}
        result["in_progress_stage"] = int(unfinished.get("stage") or 0)
        result["in_progress_name"] = str(started_payload.get("name") or "")
        result["in_progress_at"] = str(unfinished.get("ts") or "")
    return result


def replay_digest(log: EventLog) -> str:
    """Cheap fingerprint of the whole log (used by tests and diagnostics)."""
    return log.verify_chain()[1]


def _utcnow_iso_seconds(offset_days: int = 0) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=offset_days)).isoformat()


def _mtime_days_ago(path: Path) -> float:
    return (time.time() - path.stat().st_mtime) / 86400.0


class EventSubscription:
    """Read-only incremental cursor over an :class:`EventLog` (P-289).

    ``poll`` returns events newer than the cursor and advances it.  It never
    calls ``append`` and isolates callback failures in ``errors`` so a bad
    subscriber cannot affect the run.
    """

    def __init__(
        self,
        log: EventLog,
        *,
        from_seq: int = 0,
        callback: Callable[[dict], None] | None = None,
    ) -> None:
        self.log = log
        self.cursor = max(0, int(from_seq))
        self.callback = callback
        self.errors: list[str] = []

    def poll(self) -> list[dict]:
        events = self.log.read_after(self.cursor)
        for event in events:
            try:
                self.cursor = max(self.cursor, int(event.get("seq", 0)))
            except (TypeError, ValueError):
                self.errors.append(f"event without a usable seq: {event!r}")
                continue
            if self.callback is not None:
                try:
                    self.callback(event)
                except Exception as exc:  # noqa: BLE001 - subscriber isolation
                    self.errors.append(f"{type(exc).__name__}: {exc}")
        return events

    def drain(self) -> list[dict]:
        """Alias for ``poll`` (readability at call sites)."""
        return self.poll()
