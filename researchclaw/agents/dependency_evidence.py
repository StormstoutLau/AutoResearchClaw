"""P-309: offline dependency evidence for code generation.

The generator frequently misremembers third-party APIs (Spracklen et al.,
USENIX Security 2025: 21.7% of packages/imports in generated code are
hallucinated on average).  Installed distributions are a deterministic source
of truth: their signatures and metadata are already on disk, so no network or
MCP tool call is required.

Only packages *mentioned in the plan* are inspected, and the rendered block is
bounded, so prompt growth stays proportional to the task.
"""

from __future__ import annotations

import ast
import functools
import importlib.metadata as _metadata
import importlib.util
import re
from pathlib import Path

MAX_FILES_SCANNED = 120
MAX_CHARS_DEFAULT = 4000
_SKIP_MODULES = {
    "test", "tests", "setup", "_distutils_hack", "pip", "wheel", "pkg_resources",
}


@functools.lru_cache(maxsize=1)
def _installed_modules() -> dict[str, str]:
    """Top-level importable module name -> distribution name."""
    mapping: dict[str, str] = {}
    for dist in _metadata.distributions():
        try:
            name = dist.metadata["Name"]
        except Exception:  # noqa: BLE001 - broken metadata must not break stage
            continue
        if not name:
            continue
        top_level = ""
        try:
            top_level = (dist.read_text("top_level.txt") or "").strip()
        except Exception:  # noqa: BLE001
            top_level = ""
        for module in top_level.splitlines():
            module = module.strip()
            if module and module not in _SKIP_MODULES:
                mapping.setdefault(module, name)
    return mapping


@functools.lru_cache(maxsize=128)
def _distribution_summary(dist_name: str) -> tuple[str, str]:
    """``(version, summary)`` from installed metadata; empty strings if absent."""
    try:
        version = _metadata.version(dist_name)
        dist = _metadata.distribution(dist_name)
        text = dist.read_text("METADATA") or ""
    except Exception:  # noqa: BLE001
        return "", ""
    summary = ""
    for line in text.splitlines():
        if line.lower().startswith("summary:"):
            summary = line.split(":", 1)[1].strip()
            break
    return version, summary


def mentioned_packages(text: str, *, limit: int = 4) -> list[str]:
    """Installed top-level modules named in *text*, in mention order."""
    lowered = str(text or "").lower()
    if not lowered:
        return []
    found: list[str] = []
    for module in _installed_modules():
        if module.lower() in _SKIP_MODULES:
            continue
        if re.search(rf"\b{re.escape(module)}\b", lowered):
            found.append(module)
        if len(found) >= limit:
            break
    return found


def _format_arguments(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    parts: list[str] = []
    args = node.args
    positional = list(args.posonlyargs) + list(args.args)
    defaults = list(args.defaults)
    for index, arg in enumerate(positional):
        if arg.arg in ("self", "cls"):
            continue
        default_index = index - (len(positional) - len(defaults))
        if default_index >= 0:
            parts.append(f"{arg.arg}=...")
        else:
            parts.append(arg.arg)
    if args.vararg:
        parts.append(f"*{args.vararg.arg}")
    for arg in args.kwonlyargs:
        parts.append(f"{arg.arg}=...")
    if args.kwarg:
        parts.append(f"**{args.kwarg.arg}")
    return ", ".join(parts)


def module_signatures(module: str, *, limit: int = 6) -> list[str]:
    """Public top-level ``def``/``class`` signatures found in *module*."""
    try:
        spec = importlib.util.find_spec(module)
    except (ImportError, ValueError):
        return []
    if spec is None:
        return []
    if spec.origin and spec.origin.endswith(".py"):
        files_to_scan = [Path(spec.origin)]
    elif spec.submodule_search_locations:
        files_to_scan = sorted(
            Path(next(iter(spec.submodule_search_locations))).rglob("*.py")
        )
    else:
        return []

    signatures: list[str] = []
    for path in files_to_scan[:MAX_FILES_SCANNED]:
        if len(signatures) >= limit:
            break
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
        except (OSError, SyntaxError):
            continue
        for node in tree.body:
            if len(signatures) >= limit:
                break
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name.startswith("_"):
                    continue
                signatures.append(
                    f"{module}.{node.name}({_format_arguments(node)})"
                )
            elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                init = next(
                    (
                        child
                        for child in node.body
                        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and child.name == "__init__"
                    ),
                    None,
                )
                args = _format_arguments(init) if init else ""
                signatures.append(f"{module}.{node.name}({args})")
    return signatures


def build_dependency_evidence(
    text: str,
    *,
    max_packages: int = 4,
    max_symbols: int = 6,
    max_chars: int = MAX_CHARS_DEFAULT,
) -> str:
    """Render an offline API reference for packages named in *text*.

    Returns an empty string when nothing is mentioned, so callers can append
    the result unconditionally.
    """
    packages = mentioned_packages(text, limit=max_packages)
    if not packages:
        return ""
    blocks: list[str] = []
    for module in packages:
        dist_name = _installed_modules().get(module, module)
        version, summary = _distribution_summary(dist_name)
        header = f"### {dist_name} {version}".rstrip()
        if summary:
            header += f" — {summary}"
        lines = [header]
        lines.extend(
            f"- {signature}"
            for signature in module_signatures(module, limit=max_symbols)
        )
        blocks.append("\n".join(lines))
    rendered = (
        "## Installed dependency API reference (offline, authoritative)\n"
        + "\n\n".join(blocks)
    )
    if len(rendered) > max_chars:
        rendered = rendered[:max_chars].rstrip() + "\n…"
    return rendered
