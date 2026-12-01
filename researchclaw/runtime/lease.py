"""Single-run lease with fencing tokens (G1a / A1-4).

Design authority: ``spec/arc-g1-readiness-research/DESIGN.md`` §4 and
``spec/arc-q5-decision-method/RESEARCH.md`` §8 (K-2).

Rules
-----
- One writer per run: ``acquire`` fails with :class:`LeaseBusy` when a live
  lease is held by another owner.
- The same owner may re-acquire (idempotent resume) without bumping fencing.
- Every acquisition by a *different* owner increments ``fencing``; writers
  reject events whose token is lower than the highest one seen.
- An expired lease may be taken over, but only with a higher fencing token.
"""
from __future__ import annotations

import json
import os
import socket
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

LEASE_NAME = "lease.json"
LOCK_NAME = "lease.lock"
DEFAULT_TTL_SECONDS = 300


class LeaseBusy(RuntimeError):
    """Another live owner holds the lease."""


class LeaseLost(RuntimeError):
    """The lease is missing, expired, or owned by somebody else."""


@dataclass(frozen=True)
class Lease:
    owner: str
    pid: int
    acquired_at: str
    expires_at: str
    fencing: int
    released: bool = False
    # P-251 (W5): process identity defeats PID reuse.  Both fields are best
    # effort; an empty value means "unknown" and callers must fail safe.
    boot_id: str = ""
    pid_start_time: str = ""

    def to_dict(self) -> dict:
        return {
            "owner": self.owner,
            "pid": self.pid,
            "acquired_at": self.acquired_at,
            "expires_at": self.expires_at,
            "fencing": self.fencing,
            "released": self.released,
            "boot_id": self.boot_id,
            "pid_start_time": self.pid_start_time,
        }


def default_owner() -> str:
    return "%s:%d" % (socket.gethostname(), os.getpid())


def _path(run_dir: str | Path) -> Path:
    return Path(run_dir) / LEASE_NAME


def _now(now: datetime | None = None) -> datetime:
    return now or datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def read_lease(run_dir: str | Path) -> Lease | None:
    p = _path(run_dir)
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    try:
        return Lease(
            owner=str(data["owner"]),
            pid=int(data.get("pid", 0)),
            acquired_at=str(data.get("acquired_at", "")),
            expires_at=str(data["expires_at"]),
            fencing=int(data.get("fencing", 0)),
            released=bool(data.get("released", False)),
            boot_id=str(data.get("boot_id", "")),
            pid_start_time=str(data.get("pid_start_time", "")),
        )
    except (KeyError, TypeError, ValueError):
        return None


def _write(run_dir: Path, lease: Lease) -> None:
    target = _path(run_dir)
    tmp = target.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(lease.to_dict(), indent=2, ensure_ascii=False))
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, target)


def is_expired(lease: Lease, *, now: datetime | None = None) -> bool:
    try:
        return _parse(lease.expires_at) <= _now(now)
    except ValueError:
        return True


@contextmanager
def _lease_lock(run_dir: Path, owner: str, *, ttl: int = DEFAULT_TTL_SECONDS,
                now: datetime | None = None):
    """Hold the cross-process lease lock for the duration of the block (P-134).

    ``renew`` used to be an unlocked read-modify-write; a stale read could
    overwrite a concurrent takeover and roll ``fencing`` back. Both paths now
    share this lock.
    """
    run_dir.mkdir(parents=True, exist_ok=True)
    lock = run_dir / LOCK_NAME
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        # A stale lock left by a crashed process must not deadlock the run.
        try:
            age = _now(now).timestamp() - lock.stat().st_mtime
        except OSError:
            age = ttl + 1
        if age <= ttl:
            raise LeaseBusy("lease lock is held by another process")
        try:
            lock.unlink()
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except (OSError, FileExistsError) as exc:
            raise LeaseBusy("could not take the lease lock") from exc

    try:
        try:
            os.write(fd, owner.encode("utf-8"))
        finally:
            os.close(fd)
        yield
    finally:
        try:
            lock.unlink()
        except OSError:
            pass


def _linux_pid_start_time(pid: int) -> str:
    """Field 22 (starttime) of ``/proc/<pid>/stat``.

    ``comm`` may contain spaces and parentheses, so split after the last ``)``
    (the common off-by-one trap).  After the split, ``state`` is field 3 and
    ``starttime`` is field 22 → index 19.
    """
    try:
        stat = Path("/proc/%d/stat" % int(pid)).read_text(encoding="utf-8")
    except OSError:
        return ""
    parts = stat.rsplit(")", 1)
    if len(parts) != 2:
        return ""
    fields = parts[1].split()
    if len(fields) <= 19:
        return ""
    return fields[19]


def _windows_pid_start_time(pid: int) -> str:
    try:
        import ctypes
        from ctypes import wintypes

        process_query_limited_information = 0x1000
        handle = ctypes.windll.kernel32.OpenProcess(
            process_query_limited_information, False, int(pid))
        if not handle:
            return ""
        created = wintypes.FILETIME()
        exited = wintypes.FILETIME()
        kernel = wintypes.FILETIME()
        user = wintypes.FILETIME()
        ok = ctypes.windll.kernel32.GetProcessTimes(
            handle, ctypes.byref(created), ctypes.byref(exited),
            ctypes.byref(kernel), ctypes.byref(user),
        )
        ctypes.windll.kernel32.CloseHandle(handle)
        if not ok:
            return ""
        return str((created.dwHighDateTime << 32) | created.dwLowDateTime)
    except (AttributeError, OSError, ValueError):
        return ""


def boot_identity(pid: int) -> tuple[str, str]:
    """Return ``(boot_id, pid_start_time)`` or ``("", "")`` when unknown.

    Linux uses ``/proc/sys/kernel/random/boot_id`` and the process starttime;
    Windows derives a boot epoch from ``GetTickCount64`` and the process
    creation time.  In containers ``boot_id`` is host-kernel scoped, which is
    still stable for one node.  Unknown identity must never be treated as
    "dead" by callers.
    """
    if pid is None or int(pid) <= 0:
        return "", ""
    if os.name == "nt":
        try:
            import ctypes

            uptime_ms = int(ctypes.windll.kernel32.GetTickCount64())
        except (AttributeError, OSError, ValueError):
            uptime_ms = 0
        boot_id = (
            "%s:%d" % (socket.gethostname(), int(time.time() - uptime_ms / 1000))
            if uptime_ms
            else ""
        )
        return boot_id, _windows_pid_start_time(int(pid))
    boot_id = ""
    try:
        boot_id = Path("/proc/sys/kernel/random/boot_id").read_text(
            encoding="utf-8").strip()
    except OSError:
        boot_id = ""
    return boot_id, _linux_pid_start_time(int(pid))


def acquire(
    run_dir: str | Path,
    *,
    owner: str | None = None,
    ttl: int = DEFAULT_TTL_SECONDS,
    now: datetime | None = None,
) -> Lease:
    """Acquire or renew the run lease. Raises :class:`LeaseBusy` on conflict."""
    run_dir = Path(run_dir)
    me = owner or default_owner()
    boot_id, pid_start = boot_identity(os.getpid())
    with _lease_lock(run_dir, me, ttl=ttl, now=now):
        current = read_lease(run_dir)
        moment = _now(now)
        if current is not None and not current.released and not is_expired(current, now=moment):
            if current.owner == me:
                lease = Lease(
                    owner=me, pid=os.getpid(),
                    acquired_at=current.acquired_at,
                    expires_at=_iso(moment + timedelta(seconds=ttl)),
                    fencing=current.fencing,
                    boot_id=boot_id,
                    pid_start_time=pid_start,
                )
                _write(run_dir, lease)
                return lease
            raise LeaseBusy("run is leased by %s until %s"
                            % (current.owner, current.expires_at))
        # Free (missing / released / expired): monotonic fencing across holders.
        fencing = (current.fencing if current is not None else 0) + 1
        lease = Lease(
            owner=me, pid=os.getpid(),
            acquired_at=_iso(moment),
            expires_at=_iso(moment + timedelta(seconds=ttl)),
            fencing=fencing,
            boot_id=boot_id,
            pid_start_time=pid_start,
        )
        _write(run_dir, lease)
        return lease


def renew(
    run_dir: str | Path,
    lease: Lease,
    *,
    ttl: int = DEFAULT_TTL_SECONDS,
    now: datetime | None = None,
) -> Lease:
    """Extend a lease. Raises :class:`LeaseLost` if we no longer own it."""
    run_dir = Path(run_dir)
    try:
        with _lease_lock(run_dir, lease.owner, ttl=ttl, now=now):
            current = read_lease(run_dir)
            if (
                current is None
                or current.released
                or current.owner != lease.owner
                or current.fencing != lease.fencing
            ):
                raise LeaseLost("lease is no longer owned by %s" % lease.owner)
            moment = _now(now)
            updated = Lease(
                owner=lease.owner, pid=lease.pid,
                acquired_at=lease.acquired_at,
                expires_at=_iso(moment + timedelta(seconds=ttl)),
                fencing=lease.fencing,
                boot_id=lease.boot_id,
                pid_start_time=lease.pid_start_time,
            )
            _write(run_dir, updated)
            return updated
    except LeaseBusy as exc:
        raise LeaseLost("lease is no longer owned by %s" % lease.owner) from exc


def release(run_dir: str | Path, lease: Lease) -> None:
    """Mark the lease released if we still own it (best effort, never raises).

    The record is kept (with ``released: true``) so ``fencing`` stays monotonic
    across holders — deleting it would let the next owner restart at 1.
    """
    current = read_lease(run_dir)
    if current is None or current.owner != lease.owner or current.fencing != lease.fencing:
        return
    try:
        _write(Path(run_dir), Lease(
            owner=lease.owner, pid=lease.pid,
            acquired_at=lease.acquired_at,
            expires_at=_iso(_now()),
            fencing=lease.fencing,
            released=True,
            boot_id=lease.boot_id,
            pid_start_time=lease.pid_start_time,
        ))
    except OSError:
        pass


def check_fencing(lease: Lease, seen_max: int) -> bool:
    """Writers must reject tokens lower than the highest already observed."""
    return lease.fencing >= seen_max


def is_pid_alive(pid: int) -> bool:
    """Best-effort liveness check used to reclaim leases from dead workers.

    Windows note: ``os.kill(pid, 0)`` is **not** a probe there — it calls
    TerminateProcess. Use OpenProcess + GetExitCodeProcess instead.
    """
    if not pid or pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.name == "nt":
        try:
            import ctypes

            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            STILL_ACTIVE = 259
            handle = ctypes.windll.kernel32.OpenProcess(
                PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not handle:
                return False
            try:
                code = ctypes.c_ulong()
                ok = ctypes.windll.kernel32.GetExitCodeProcess(
                    handle, ctypes.byref(code))
                return bool(ok) and code.value == STILL_ACTIVE
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
        except Exception:  # noqa: BLE001 - never steal a live lease on doubt
            return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True          # exists but owned by somebody else
    except (OSError, AttributeError):
        return True          # cannot tell → assume alive


def is_lease_live(lease: Lease, *, now: datetime | None = None) -> bool:
    """Whether a lease still belongs to a live process (P-251 W5).

    Expired/released leases are not live.  When identity is recorded, PID
    liveness is only trusted if boot_id/start time also match; when identity is
    unavailable on either side, fall back to PID liveness (fail safe: never
    reclaim on doubt).
    """
    if lease.released or is_expired(lease, now=now):
        return False
    if not is_pid_alive(lease.pid):
        return False
    if not lease.boot_id and not lease.pid_start_time:
        return True
    boot_id, pid_start = boot_identity(lease.pid)
    if not boot_id and not pid_start:
        return True
    if lease.boot_id and boot_id and lease.boot_id != boot_id:
        return False
    if lease.pid_start_time and pid_start and lease.pid_start_time != pid_start:
        return False
    return True


class LeaseKeeper:
    """Background renewal thread (P-030 R-3).

    Long stages can outlive the lease TTL; without renewal a second worker
    may legally take over (fencing+1) and both would write. The keeper
    renews every ``interval`` seconds (default TTL/3) and calls ``on_lost``
    once if the lease is gone. It never writes events, so it cannot race the
    writer's ``seq``.
    """

    def __init__(self, run_dir, lease: Lease, *, ttl: int = DEFAULT_TTL_SECONDS,
                 interval: float | None = None, on_lost=None) -> None:
        import threading
        self.run_dir = Path(run_dir)
        self.lease = lease
        self.ttl = ttl
        self.interval = interval or max(1.0, ttl / 3.0)
        self.on_lost = on_lost
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True,
                                        name="lease-keeper")

    def start(self) -> "LeaseKeeper":
        self._thread.start()
        return self

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self.lease = renew(self.run_dir, self.lease, ttl=self.ttl)
            except LeaseLost:
                if self.on_lost is not None:
                    try:
                        self.on_lost()
                    except Exception:  # noqa: BLE001 - callback must not kill the thread
                        pass
                return

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=2.0)
