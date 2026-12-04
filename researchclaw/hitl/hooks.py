"""HITL hook system: extensible lifecycle hooks (P-287/P-288).

Hooks can be registered as Python callables, discovered from package entry
points (``researchclaw.hooks``), or supplied as executable scripts in
``{run_dir}/hooks/``, ``~/.researchclaw/hooks/`` and configured directories.

Script naming convention (event names use ``.`` → ``_``):

- ``pre_stage_08.sh`` / ``post_stage_08.sh`` — stage-scoped legacy names
- ``on_error.sh`` / ``on_pause.sh``
- ``run_start.sh``, ``stage_post.sh``, ``gate_decision.sh`` — generic events

Execution order is ``(priority, name)`` ascending; a per-hook timeout applies
to both callables and scripts.  Shell execution is opt-in (``allow_shell``)
and restricted to allowlisted directories; every result records the script
sha256 for traceability.
"""

from __future__ import annotations

import hashlib
import logging
import os
import queue
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

from researchclaw.utils.env import build_subprocess_env

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_SEC = 30.0
DEFAULT_PRIORITY = 100
HOOK_ENTRY_POINT_GROUP = "researchclaw.hooks"


@dataclass
class HookResult:
    """Result of a hook execution."""

    hook_name: str
    success: bool
    output: str = ""
    error: str = ""
    duration_sec: float = 0.0
    script_sha256: str = ""
    timed_out: bool = False


@dataclass(frozen=True)
class _HookEntry:
    kind: str  # pre | post | error | pause | event
    name: str
    priority: int
    callback: Callable
    stage: int | str | None = None
    event: str | None = None


class HookRegistry:
    """Registry for lifecycle hooks (callables, scripts, entry points)."""

    def __init__(
        self,
        run_dir: Path | None = None,
        global_hooks_dir: Path | None = None,
        *,
        timeout_sec: float = DEFAULT_TIMEOUT_SEC,
        allow_shell: bool = True,
        extra_dirs: Iterable[str | Path] = (),
    ) -> None:
        self.run_dir = run_dir
        self.global_hooks_dir = (
            global_hooks_dir or Path.home() / ".researchclaw" / "hooks"
        )
        self.timeout_sec = max(0.1, float(timeout_sec))
        self.allow_shell = bool(allow_shell)
        self._entries: list[_HookEntry] = []
        self._extra_dirs = [Path(item) for item in extra_dirs if str(item)]

    # -- registration -----------------------------------------------------

    def register_pre(
        self,
        stage: int | str,
        callback: Callable,
        *,
        priority: int = DEFAULT_PRIORITY,
        name: str = "",
    ) -> None:
        """Register a pre-stage hook (legacy ``(stage, name, run_dir)`` args)."""
        self._add(_HookEntry(
            kind="pre",
            name=name or f"pre_stage_{stage}",
            priority=int(priority),
            callback=callback,
            stage=stage,
        ))

    def register_post(
        self,
        stage: int | str,
        callback: Callable,
        *,
        priority: int = DEFAULT_PRIORITY,
        name: str = "",
    ) -> None:
        self._add(_HookEntry(
            kind="post",
            name=name or f"post_stage_{stage}",
            priority=int(priority),
            callback=callback,
            stage=stage,
        ))

    def register_error(
        self,
        callback: Callable,
        *,
        priority: int = DEFAULT_PRIORITY,
        name: str = "",
    ) -> None:
        self._add(_HookEntry(
            kind="error",
            name=name or "on_error",
            priority=int(priority),
            callback=callback,
        ))

    def register_pause(
        self,
        callback: Callable,
        *,
        priority: int = DEFAULT_PRIORITY,
        name: str = "",
    ) -> None:
        self._add(_HookEntry(
            kind="pause",
            name=name or "on_pause",
            priority=int(priority),
            callback=callback,
        ))

    def register_event(
        self,
        event: str,
        callback: Callable,
        *,
        priority: int = DEFAULT_PRIORITY,
        name: str = "",
    ) -> None:
        """Register a lifecycle event hook (``"*"`` matches every event)."""
        self._add(_HookEntry(
            kind="event",
            name=name or f"event_{event}",
            priority=int(priority),
            callback=callback,
            event=str(event),
        ))

    def _add(self, entry: _HookEntry) -> None:
        self._entries.append(entry)

    def load_entry_points(
        self, group: str = HOOK_ENTRY_POINT_GROUP,
    ) -> list[str]:
        """Load plugins from ``importlib.metadata``; return load errors.

        A plugin may expose ``register_hooks(registry)`` or be a callable
        with ``rc_event`` / ``rc_priority`` attributes.
        """
        errors: list[str] = []
        try:
            from importlib.metadata import entry_points

            discovered = entry_points()
            if hasattr(discovered, "select"):
                selected = list(discovered.select(group=group))
            elif isinstance(discovered, dict):  # pragma: no cover - old API
                selected = list(discovered.get(group, ()))
            else:  # test doubles / modern fast path
                selected = list(discovered)
        except Exception as exc:  # noqa: BLE001 - discovery is best-effort
            return [f"hook entry-point discovery failed: {exc}"]
        for entry in selected:
            try:
                plugin = entry.load()
                if hasattr(plugin, "register_hooks"):
                    plugin.register_hooks(self)
                elif callable(plugin):
                    self.register_event(
                        str(getattr(plugin, "rc_event", "*")),
                        plugin,
                        priority=int(getattr(plugin, "rc_priority", DEFAULT_PRIORITY)),
                        name=entry.name,
                    )
                else:
                    raise TypeError(
                        "hook plugin must be callable or expose register_hooks"
                    )
            except Exception as exc:  # noqa: BLE001 - one bad plugin is isolated
                errors.append(f"{getattr(entry, 'name', '?')}: {exc}")
        return errors

    # -- execution --------------------------------------------------------

    def run_pre_hooks(
        self, stage_num: int, stage_name: str,
        *, context: dict[str, Any] | None = None,
    ) -> list[HookResult]:
        return self.run_hooks(
            "pre", stage_num=stage_num, stage_name=stage_name,
            event="stage.pre", context=context,
        )

    def run_post_hooks(
        self,
        stage_num: int,
        stage_name: str,
        status: str = "done",
        *,
        context: dict[str, Any] | None = None,
    ) -> list[HookResult]:
        return self.run_hooks(
            "post", stage_num=stage_num, stage_name=stage_name,
            event="stage.post", context=context, status=status,
        )

    def run_error_hooks(
        self, stage_num: int, stage_name: str, error: str,
        *, context: dict[str, Any] | None = None,
    ) -> list[HookResult]:
        return self.run_hooks(
            "error", stage_num=stage_num, stage_name=stage_name,
            event="stage.error", context=context, error=error,
        )

    def run_pause_hooks(
        self, stage_num: int, stage_name: str, reason: str,
        *, context: dict[str, Any] | None = None,
    ) -> list[HookResult]:
        return self.run_hooks(
            "pause", stage_num=stage_num, stage_name=stage_name,
            event="stage.pause", context=context, reason=reason,
        )

    def run_event_hooks(
        self, event: str, context: dict[str, Any],
    ) -> list[HookResult]:
        """Run event plugins for ``event`` (no legacy stage hooks)."""
        return self.run_hooks(
            None, stage_num=int(context.get("stage") or 0),
            stage_name=str(context.get("stage_name") or ""),
            event=event, context=context,
        )

    def run_hooks(
        self,
        kind: str | None,
        *,
        stage_num: int,
        stage_name: str,
        event: str,
        context: dict[str, Any] | None = None,
        status: str = "done",
        error: str = "",
        reason: str = "",
    ) -> list[HookResult]:
        """Run matching callables in ``(priority, name)`` order + scripts."""
        payload = context or {
            "event": event,
            "stage": stage_num,
            "stage_name": stage_name,
            "status": status,
            "error": error,
        }
        entries = self._matching(kind, stage_num, event)
        results: list[HookResult] = []
        for entry in entries:
            if entry.kind == "event":
                results.append(self._run_callable(
                    entry.name,
                    entry.callback,
                    payload,
                    priority=entry.priority,
                ))
            else:
                args = self._legacy_args(
                    entry.kind, stage_num, stage_name, status, error, reason,
                )
                results.append(self._run_callable(
                    entry.name,
                    entry.callback,
                    *args,
                    priority=entry.priority,
                ))
        if self.allow_shell:
            names = self._script_names(kind, stage_num, event)
            results.extend(self._run_shell_hooks(names, stage_num, stage_name))
        return results

    def _matching(
        self, kind: str | None, stage_num: int, event: str,
    ) -> list[_HookEntry]:
        selected = [
            entry for entry in self._entries
            if (
                kind is not None
                and entry.kind == kind
                and (
                    entry.stage is None
                    or entry.stage == stage_num
                    or entry.stage == "*"
                )
            ) or (
                entry.kind == "event"
                and (entry.event == event or entry.event == "*")
            )
        ]
        return sorted(selected, key=lambda item: (item.priority, item.name))

    @staticmethod
    def _legacy_args(
        kind: str,
        stage_num: int,
        stage_name: str,
        status: str,
        error: str,
        reason: str,
    ) -> tuple:
        if kind == "pre":
            return (stage_num, stage_name)
        if kind == "post":
            return (stage_num, stage_name, status)
        if kind == "error":
            return (stage_num, stage_name, error)
        return (stage_num, stage_name, reason)

    @staticmethod
    def _script_names(
        kind: str | None, stage_num: int, event: str,
    ) -> list[str]:
        names: list[str] = []
        if kind == "pre":
            names.append(f"pre_stage_{stage_num:02d}")
        elif kind == "post":
            names.append(f"post_stage_{stage_num:02d}")
        elif kind == "error":
            names.append("on_error")
        elif kind == "pause":
            names.append("on_pause")
        names.append(event.replace(".", "_"))
        return names

    def _run_callable(
        self, name: str, hook: Callable, *args: Any,
        priority: int = DEFAULT_PRIORITY,
    ) -> HookResult:
        """Run a callable with a bounded wait (daemon thread, no hang)."""
        _ = priority
        t0 = time.monotonic()
        outcome: queue.Queue[tuple[bool, str, str]] = queue.Queue(maxsize=1)

        def _target() -> None:
            try:
                result = hook(*args)
                outcome.put((True, str(result) if result else "", ""))
            except Exception as exc:  # noqa: BLE001 - isolated hook
                outcome.put((False, "", str(exc)))

        thread = threading.Thread(
            target=_target, name=f"hook:{name}", daemon=True,
        )
        thread.start()
        thread.join(self.timeout_sec)
        if thread.is_alive():
            return HookResult(
                hook_name=name,
                success=False,
                error=f"Hook timed out ({self.timeout_sec:g}s)",
                duration_sec=time.monotonic() - t0,
                timed_out=True,
            )
        try:
            success, output, error = outcome.get_nowait()
        except queue.Empty:  # pragma: no cover - defensive
            success, output, error = False, "", "hook produced no result"
        return HookResult(
            hook_name=name,
            success=success,
            output=output,
            error=error,
            duration_sec=time.monotonic() - t0,
        )

    # -- shell hooks ------------------------------------------------------

    def _search_dirs(self) -> list[Path]:
        roots: list[Path] = []
        if self.run_dir:
            roots.append(self.run_dir / "hooks")
        if self.global_hooks_dir:
            roots.append(self.global_hooks_dir)
        roots.extend(self._extra_dirs)
        return roots

    def _run_shell_hooks(
        self, hook_names: list[str], stage_num: int, stage_name: str,
    ) -> list[HookResult]:
        results: list[HookResult] = []
        seen: set[Path] = set()
        for hooks_dir in self._search_dirs():
            root = _safe_resolve(hooks_dir)
            if root is None or not root.is_dir():
                continue
            for hook_name in hook_names:
                for ext in (".sh", ".py", ""):
                    script = root / f"{hook_name}{ext}"
                    if not script.is_file() or not os.access(script, os.X_OK):
                        continue
                    resolved = _safe_resolve(script)
                    if resolved is None or resolved in seen:
                        continue
                    if not _is_relative_to(resolved, root):
                        logger.warning(
                            "skipping hook outside allowlist: %s", script,
                        )
                        continue
                    seen.add(resolved)
                    results.append(self._run_script(
                        resolved, hook_name, stage_num, stage_name,
                    ))
        return results

    def _run_script(
        self,
        script: Path,
        hook_name: str,
        stage_num: int,
        stage_name: str,
    ) -> HookResult:
        """Execute a shell/Python script hook with a sanitized environment."""
        overrides = {
            "RC_STAGE_NUM": str(stage_num),
            "RC_STAGE_NAME": stage_name,
            "RC_HOOK_NAME": hook_name,
            # Shell hooks never inherit network/proxy configuration.
            "NO_PROXY": "*",
            "no_proxy": "*",
        }
        if self.run_dir:
            overrides["RC_RUN_DIR"] = str(self.run_dir)

        try:
            digest = hashlib.sha256(script.read_bytes()).hexdigest()
        except OSError:
            digest = ""
        t0 = time.monotonic()
        try:
            result = subprocess.run(
                [str(script)],
                capture_output=True,
                text=True,
                timeout=self.timeout_sec,
                env=build_subprocess_env(overrides),
                cwd=str(self.run_dir) if self.run_dir else None,
            )
            return HookResult(
                hook_name=f"{hook_name} ({script.name})",
                success=result.returncode == 0,
                output=result.stdout[:1000],
                error=result.stderr[:500] if result.returncode != 0 else "",
                duration_sec=time.monotonic() - t0,
                script_sha256=digest,
            )
        except subprocess.TimeoutExpired:
            return HookResult(
                hook_name=f"{hook_name} ({script.name})",
                success=False,
                error=f"Hook timed out ({self.timeout_sec:g}s)",
                duration_sec=time.monotonic() - t0,
                script_sha256=digest,
                timed_out=True,
            )
        except Exception as exc:  # noqa: BLE001 - isolated hook
            return HookResult(
                hook_name=f"{hook_name} ({script.name})",
                success=False,
                error=str(exc),
                duration_sec=time.monotonic() - t0,
                script_sha256=digest,
            )


def _safe_resolve(path: Path) -> Path | None:
    try:
        return path.resolve()
    except OSError:
        return None


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False
