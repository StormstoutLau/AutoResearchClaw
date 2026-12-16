"""Deterministic edit application for Stage 10 repair (P-236).

Why this module exists
----------------------
Every repair path used to ask the model for a *complete file*.  The output
therefore grew with the file, and a 33.9 KB module was truncated on every
round until it shrank to an empty shell (runs O–S).  The reference agents
(Codex ``apply-patch``, Claude Code ``Edit``, OpenHands
``str_replace_editor``) all do the opposite: the model returns a locator plus
replacement text, and the host applies it deterministically.

This module is that host.  It parses the edit protocol, resolves anchors with
the same four-level fallback as Codex (exact → trailing whitespace → leading
whitespace → Unicode punctuation), applies all edits in memory, and validates
the result before anything reaches disk (DESIGN P-236 D-1..D-9).

Protocol (kept deliberately small — no JSON escaping of code)::

    @@EDIT data.py
    ---OLD---
    <exact current lines>
    ---NEW---
    <replacement>
    @@END

    @@INSERT data.py after=load_data
    ---NEW---
    <new top-level definition>
    @@END

``@@EDIT ... replace_all`` rewrites every occurrence.  Anything else is a
protocol error and the caller keeps the previous file.
"""
from __future__ import annotations

import ast
import difflib
import re
import textwrap
from dataclasses import dataclass, field

# D-1: files at or above this many lines are repaired with edits, not rewrites.
BLOCK_EDIT_MIN_LINES = 400

_EDIT_RE = re.compile(
    r"^@@EDIT\s+([\w./\\-]+)(?:\s+(replace_all))?\s*$"
)
_INSERT_RE = re.compile(
    r"^@@INSERT\s+([\w./\\-]+)\s+after\s*=\s*([A-Za-z_][\w.]*)\s*$"
)
_END_RE = re.compile(r"^@@END\s*$")
_OLD_MARK_RE = re.compile(r"^---OLD---\s*$")
_NEW_MARK_RE = re.compile(r"^---NEW---\s*$")
_BARE_FENCE_RE = re.compile(r"^```\s*(?:python|py)?\s*$", re.IGNORECASE)
_FILENAME_RE = re.compile(r"^\s*(?:#\s*)?filename\s*:", re.IGNORECASE)
_CODE_START_RE = re.compile(
    r"^(?:"
    r"from\s+\S+\s+import|import\s+\S+|"
    r"def\s+\w+|class\s+\w+|async\s+def\s+\w+|"
    r"@[\w.]+|#|'''|\"\"\"|"
    r"[A-Za-z_]\w*\s*(?::[^=]+)?=|"
    r"if\s+__name__|try\s*:|with\s+\S"
    r")"
)

_SECRET_RES = (
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._-]{16,}"),
)

_UNICODE_MAP = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u00a0": " ",
    "\uff0c": ",", "\uff1a": ":", "\uff08": "(", "\uff09": ")",
    "\u3002": ".", "\u3001": ",",
})


class PatchError(Exception):
    """One edit could not be applied deterministically.

    ``code`` is the stable reason the repair trace records; ``detail`` is the
    human-readable part.  Callers must never guess around a failure.
    """

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)


@dataclass(frozen=True)
class EditSpec:
    """One protocol edit.

    ``old`` is ``None`` for an insertion anchored by ``after`` (D-5).  ``new``
    is the replacement block; an empty ``new`` deletes the old block.
    """

    file: str
    new: str
    old: str | None = None
    replace_all: bool = False
    after: str | None = None


@dataclass
class PatchResult:
    """Outcome of applying a list of edits to one file."""

    text: str
    applied: int = 0
    levels: list[str] = field(default_factory=list)
    bytes_before: int = 0
    bytes_after: int = 0
    changed_lines: int = 0

    @property
    def changed(self) -> bool:
        return self.bytes_before != self.bytes_after or self.changed_lines > 0


def line_count(code: str) -> int:
    """Total physical lines — the D-1 protocol threshold unit."""
    return len(str(code or "").splitlines())


def protocol_for(code: str) -> str:
    """``block_edit`` for large files, ``whole_file`` otherwise (D-1)."""
    return "block_edit" if line_count(code) >= BLOCK_EDIT_MIN_LINES else "whole_file"


def has_edit_markers(text: str) -> bool:
    for line in str(text or "").splitlines():
        stripped = line.strip()
        if _EDIT_RE.match(stripped) or _INSERT_RE.match(stripped):
            return True
    return False


def _normalizers():
    """D-2 matching ladder; each step is strictly more forgiving."""
    return (
        ("exact", lambda line: line),
        ("rstrip", lambda line: line.rstrip()),
        ("strip", lambda line: line.strip()),
        ("unicode", lambda line: _normalize_unicode(line).strip()),
    )


def _normalize_unicode(line: str) -> str:
    return str(line).translate(_UNICODE_MAP)


def _trim_trailing_blank(lines: list[str]) -> list[str]:
    out = list(lines)
    while out and not out[-1].strip():
        out.pop()
    return out


def _find_anchor(
    source_lines: list[str], old_lines: list[str], normalize,
) -> list[int]:
    """All start indexes where ``old_lines`` matches under ``normalize``."""
    needle = _trim_trailing_blank([normalize(line) for line in old_lines])
    if not needle:
        raise PatchError("empty_edit", "old block has no non-blank line")
    hay = [normalize(line) for line in source_lines]
    width = len(needle)
    hits = [
        index
        for index in range(0, len(hay) - width + 1)
        if hay[index:index + width] == needle
    ]
    return hits


def _block_parses(block: str) -> bool:
    """D-2: an edit unit must be a syntactically complete block.

    Top-level definitions parse as-is.  Indented fragments (a few statements
    inside a function) are accepted when they parse inside a synthetic
    function/class/if body — this keeps small in-function fixes legal while
    still rejecting ``def broken(:``.
    """
    if not str(block or "").strip():
        return True  # deletion
    text = textwrap.dedent(str(block).rstrip("\n"))
    candidates = (
        text,
        "def _p236_ctx():\n" + textwrap.indent(text, "    "),
        "class _P236Ctx:\n" + textwrap.indent(text, "    "),
        "if True:\n" + textwrap.indent(text, "    "),
    )
    for candidate in candidates:
        try:
            ast.parse(candidate)
            return True
        except SyntaxError:
            continue
    return False


def _definition_nodes(body: list[ast.stmt]) -> dict[str, list[ast.AST]]:
    defs: dict[str, list[ast.AST]] = {}
    for node in body:
        name = getattr(node, "name", None)
        if name and isinstance(
            node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef),
        ):
            defs.setdefault(str(name), []).append(node)
    return defs


def _resolve_insert_anchor(tree: ast.Module, anchor: str) -> ast.AST | None:
    """P-377 (G-2): resolve ``name``, ``Class.method``, or unique class member."""
    parts = [part for part in str(anchor or "").split(".") if part]
    if not parts:
        return None
    body: list[ast.stmt] = tree.body
    for index, part in enumerate(parts):
        matches = _definition_nodes(body).get(part) or []
        if not matches:
            break
        found = matches[-1]  # a later definition shadows an earlier one
        if index == len(parts) - 1:
            return found
        if not isinstance(found, ast.ClassDef):
            return None
        body = found.body
    if len(parts) == 1:
        hits: list[ast.AST] = []
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            hits.extend(_definition_nodes(node.body).get(parts[0]) or [])
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            raise PatchError(
                "anchor_missing",
                f"anchor {anchor!r} matches {len(hits)} class definitions; "
                "qualify it as Class.method",
            )
    return None


def _insert_after(source: str, anchor: str, block: str) -> str:
    """D-5 / P-377 (G-2): append a definition after the anchored definition.

    Anchors resolve top-level definitions, dotted class paths
    (``Class.method``), and a bare member name when it is unique across
    top-level classes.  A class-member anchor inserts the block as a sibling
    member at the anchor's indentation.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise PatchError(
            "syntax_error", f"current file does not parse: {exc.msg}",
        ) from exc
    target = _resolve_insert_anchor(tree, anchor)
    if target is None:
        raise PatchError(
            "anchor_missing", f"definition {anchor!r} not found",
        )
    if not _block_parses(block):
        raise PatchError("block_syntax", "inserted definition does not parse")
    lines = source.splitlines()
    end = int(getattr(target, "end_lineno", 0) or 0)
    if end <= 0:
        raise PatchError("anchor_missing", f"{anchor!r} has no end line")
    col = int(getattr(target, "col_offset", 0) or 0)
    if col > 0:
        dedented = textwrap.dedent(str(block).rstrip("\n")).splitlines()
        prefix = " " * col
        block_lines = [
            prefix + line if line.strip() else line for line in dedented
        ]
    else:
        block_lines = str(block).rstrip("\n").splitlines()
    insertion = [""] + block_lines + [""]
    lines[end:end] = insertion
    text = "\n".join(lines)
    return text + ("\n" if source.endswith("\n") else "")


def _changed_lines(before: str, after: str) -> int:
    diff = difflib.unified_diff(
        before.splitlines(), after.splitlines(), lineterm="", n=0,
    )
    return sum(
        1
        for line in diff
        if (line.startswith("+") or line.startswith("-"))
        and not line.startswith(("+++", "---"))
    )


def apply_edits(
    source: str,
    specs: list[EditSpec],
    *,
    file_name: str = "",
    syntax_check: bool = True,
) -> PatchResult:
    """Apply every edit in memory or raise ``PatchError`` (D-2/D-3).

    Nothing is written here.  A failure on the second edit leaves no trace of
    the first, which is what the caller's atomic write relies on.
    """
    if not specs:
        raise PatchError("empty_edit", "no edits were requested")
    text = str(source)
    applied = 0
    levels: list[str] = []
    for spec in specs:
        if spec.after is not None:
            text = _insert_after(text, spec.after, spec.new)
            applied += 1
            levels.append("after")
            continue
        if spec.old is None or not str(spec.old).strip():
            raise PatchError("empty_edit", "edit has no OLD block")
        if str(spec.old) == str(spec.new):
            raise PatchError("no_change", "OLD and NEW are identical")
        if not _block_parses(spec.new):
            raise PatchError("block_syntax", "NEW block does not parse")
        lines = text.split("\n")
        old_lines = str(spec.old).rstrip("\n").splitlines()
        hit_level = ""
        hits: list[int] = []
        for name, normalize in _normalizers():
            hits = _find_anchor(lines, old_lines, normalize)
            if hits:
                hit_level = name
                break
        if not hits:
            raise PatchError(
                "anchor_missing", "OLD block was not found in the current file",
            )
        if len(hits) > 1 and not spec.replace_all:
            raise PatchError(
                "multiple_matches",
                f"OLD block matches {len(hits)} places; add replace_all or more context",
            )
        width = len(_trim_trailing_blank(old_lines))
        chosen = hits if spec.replace_all else hits[:1]
        new_lines = str(spec.new).rstrip("\n").splitlines()
        for start in reversed(sorted(chosen)):
            lines[start:start + width] = new_lines
        text = "\n".join(lines)
        applied += len(chosen)
        levels.append(hit_level)
    if syntax_check and file_name.endswith(".py"):
        try:
            ast.parse(text)
        except SyntaxError as exc:
            raise PatchError(
                "syntax_error", f"{exc.msg} (line {exc.lineno})",
            ) from exc
    return PatchResult(
        text=text,
        applied=applied,
        levels=levels,
        bytes_before=len(str(source)),
        bytes_after=len(text),
        changed_lines=_changed_lines(str(source), text),
    )


def parse_edit_reply(reply: str) -> list[EditSpec]:
    """Parse the ``@@EDIT`` / ``@@INSERT`` protocol; raise on malformed input."""
    lines = str(reply or "").splitlines()
    specs: list[EditSpec] = []
    index = 0
    while index < len(lines):
        stripped = lines[index].strip()
        edit_match = _EDIT_RE.match(stripped)
        insert_match = _INSERT_RE.match(stripped)
        if not edit_match and not insert_match:
            index += 1
            continue
        block_start = index + 1
        block_end = block_start
        while block_end < len(lines):
            candidate = lines[block_end].strip()
            if _EDIT_RE.match(candidate) or _INSERT_RE.match(candidate):
                break
            block_end += 1
        block = lines[block_start:block_end]
        while block and _END_RE.match(block[-1].strip()):
            block.pop()
        if edit_match:
            specs.append(_parse_edit_block(
                edit_match.group(1), bool(edit_match.group(2)), block,
            ))
        else:
            specs.append(_parse_insert_block(
                insert_match.group(1), insert_match.group(2), block,
            ))
        index = block_end
    if not specs:
        raise PatchError("protocol_violation", "no @@EDIT/@@INSERT block found")
    return specs


def _split_sections(block: list[str]) -> tuple[list[str], list[str], bool, bool]:
    old: list[str] = []
    new: list[str] = []
    seen_old = False
    seen_new = False
    mode = ""
    for line in block:
        stripped = line.strip()
        if _OLD_MARK_RE.match(stripped):
            seen_old = True
            mode = "old"
            continue
        if _NEW_MARK_RE.match(stripped):
            seen_new = True
            mode = "new"
            continue
        if mode == "old":
            old.append(line)
        elif mode == "new":
            new.append(line)
        elif stripped:
            raise PatchError(
                "protocol_violation",
                "content outside ---OLD---/---NEW--- sections",
            )
    return old, new, seen_old, seen_new


def _parse_edit_block(
    file_name: str, replace_all: bool, block: list[str],
) -> EditSpec:
    old, new, seen_old, seen_new = _split_sections(block)
    if not seen_old or not seen_new:
        raise PatchError(
            "protocol_violation", f"{file_name}: needs ---OLD--- and ---NEW---",
        )
    return EditSpec(
        file=file_name,
        old="\n".join(old),
        new="\n".join(new),
        replace_all=replace_all,
    )


def _parse_insert_block(
    file_name: str, after: str, block: list[str],
) -> EditSpec:
    _old, new, _seen_old, seen_new = _split_sections(block)
    if not seen_new:
        raise PatchError(
            "protocol_violation", f"{file_name}: needs ---NEW---",
        )
    return EditSpec(file=file_name, old=None, new="\n".join(new), after=after)


def _looks_like_start(stripped: str) -> bool:
    if not stripped:
        return False
    if stripped.startswith("```"):
        return True
    if _EDIT_RE.match(stripped) or _INSERT_RE.match(stripped):
        return True
    if _FILENAME_RE.match(stripped):
        return True
    return bool(_CODE_START_RE.match(stripped))


def strip_reply_protocol(reply: str) -> tuple[str, bool]:
    """Drop a bare outer fence and any prose preamble (D-9).

    Returns ``(clean_text, preamble_stripped)``.  ``clean_text`` may still be
    empty when the reply contains no code at all; the caller classifies that
    as ``protocol_violation``.
    """
    text = str(reply or "").strip()
    preamble = False
    lines = text.splitlines()
    if lines and _BARE_FENCE_RE.match(lines[0].strip()):
        closing = None
        for index in range(len(lines) - 1, 0, -1):
            if lines[index].strip().startswith("```"):
                closing = index
                break
        if closing is not None:
            lines = lines[1:closing]
            preamble = True
    start = 0
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        if _looks_like_start(stripped):
            start = index
            break
        preamble = True
        continue
    else:
        return "", preamble
    clean = "\n".join(lines[start:]).strip("\n")
    return clean, preamble


def classify_reply(reply: str) -> tuple[str, str | None, dict]:
    """Return ``(kind, error, meta)`` for one repair reply (D-9).

    ``kind`` ∈ ``edits | files | code`` on success.  ``error`` is a
    ``protocol_violation: ...`` string when the reply cannot be trusted.
    """
    clean, preamble = strip_reply_protocol(reply)
    meta = {"preamble_stripped": preamble}
    if not clean.strip():
        kind = "empty" if not str(reply or "").strip() else "unknown"
        return kind, "protocol_violation: reply has no code", meta
    if has_edit_markers(clean):
        return "edits", None, meta
    if _FILENAME_RE.search(clean) or "```filename" in clean.lower():
        return "files", None, meta
    try:
        ast.parse(clean)
    except SyntaxError:
        return (
            "unknown",
            "protocol_violation: reply does not start with code, filename: "
            "or an edit marker",
            meta,
        )
    return "code", None, meta


def excerpt(text: str, limit: int = 2048) -> str:
    """Short, redacted reply excerpt for the repair trace (D-8)."""
    value = str(text or "")
    for pattern in _SECRET_RES:
        value = pattern.sub("***", value)
    if len(value) <= limit:
        return value
    return value[:limit] + f"... [truncated {len(value) - limit} chars]"
