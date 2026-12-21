"""Advanced multi-phase code generation agent.

Phases
------
1. **Blueprint Planning** — produce deep implementation blueprint with
   per-file pseudocode, tensor shapes, and generation ordering.
2. **Sequential File Generation** — generate files one-by-one following
   the dependency order from the blueprint, with CodeMem summaries.
   Falls back to single-shot generation if blueprint parsing fails.
3. **Execution-in-the-Loop** — run in sandbox, feed errors back for repair.
4. **Solution Tree Search** — explore multiple candidate implementations,
   evaluate via sandbox, select the best (optional, higher cost).
5. **Multi-Agent Review** — coder-reviewer dialog for quality assurance.

Integration
-----------
``CodeAgent`` is instantiated inside ``_execute_code_generation`` in
``executor.py`` when ``config.experiment.code_agent.enabled`` is True.
It receives the same inputs (topic, exp_plan, metric, pkg_hint) and
returns ``CodeAgentResult`` with the generated files.
"""

from __future__ import annotations

import ast
import difflib
import hashlib
import json
import logging
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Protocol

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline._helpers import (
    _close_unterminated_fence,
    _extract_named_block,
    _strip_leading_filename_line,
)
from researchclaw.llm.limits import (
    CHARS_PER_TOKEN,
    DEFAULT_OUTPUT_TOKENS,
    ModelLimits,
    UNKNOWN_LIMITS,
    ladder_start_for_role,
    output_ladder,
    prompt_budget_chars,
)
from researchclaw.pipeline import attempt_ledger
from researchclaw.pipeline.codegen_evidence import (
    blueprint_metric,
    call_site_issues,
    config_contract_delta_problems,
    contract_delta_problems,
    declared_symbols,
    ensure_data_entry_contract,
    ensure_metric_declaration,
    ensure_monitor_entry_contract,
    ensure_train_entry_contract,
    file_contract_violations,
    file_generation_contract_block,
    missing_symbols,
    symbol_contract_block,
    synthesize_constant_defaults,
)
from researchclaw.pipeline.repair_trace import record as _record_repair_trace
from researchclaw.evolution import record_stage_lesson
from researchclaw.pipeline.repair_budget import (
    DEFAULT_NO_PROGRESS_ROUNDS,
    RepairBudget,
    extract_function_names,
    function_slice,
    write_report as _write_repair_budget,
)
from researchclaw.pipeline import patch_edit
from researchclaw.pipeline.entrypoint_contract import (
    ENTRYPOINT_MAX_TOKENS,
    ENTRYPOINT_RETRY_MAX_TOKENS,
    build_entrypoint_prompt,
    entrypoint_issues,
    synthesize_entrypoint,
)

logger = logging.getLogger(__name__)


class ModuleExtractionError(RuntimeError):
    """A blueprint module could not be extracted after the 32768 escalation.

    B-34 M1-b: the previous code logged a WARNING and ``continue``d, so Stage
    10 kept generating the remaining modules, ran validation and review, and
    only failed at the evidence gate — up to hours later.  Raising here fails
    at the module that broke.  M5 adds ``symbols_missing``: the module parsed
    but does not define the names the blueprint promised.

    P-387 (S-4): deterministic generation failure is explicit ``hard_contract``
    so the executor retry loop never treats it as transient.
    """

    exit_class = "hard_contract"

    def __init__(self, *, file_name: str, reason: str) -> None:
        self.file_name = file_name
        self.reason = reason  # "truncated" | "empty" | "symbols_missing" | "syntax_error"
        super().__init__(
            f"{file_name}: module extraction failed ({reason}) — refusing to "
            "continue with a missing or partial module"
        )


# P-386 (P-385 S-1/S-2): generation-time syntax recovery switches.
# ``SYNTAX_HOIST_ENABLED=False`` restores P-268 fail-fast for misplaced
# future imports; ``SYNTAX_REPAIR_ROUNDS=0`` disables the feedback repair
# loop (P-387: values >= 2 run that many bounded rounds).  Both are
# pure-code rollback points.
SYNTAX_HOIST_ENABLED = True
SYNTAX_REPAIR_ROUNDS = 1

# P-395 (P-394 DESIGN S-1): check P-262 data-entry completeness right after
# each file compiles/contracts and before file_smoke/write; one bounded
# single-file targeted repair.  False restores the P-388 baseline (no extra
# check, no extra call, no diag key).
ENTRY_COMPLETENESS_GUARD_ENABLED = True
ENTRY_COMPLETENESS_REPAIR_ROUNDS = 1

# P-396 (S-3): if Review rewrote files and post-review exec-fix still fails
# while a pre-review sandbox-valid snapshot exists, restore that snapshot.
# False restores the C-18 baseline (keep broken review output and legacy score).
REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED = True


def _files_digest(files: dict[str, str]) -> str:
    """Stable LF-normalised digest for a generated file mapping."""
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(str(name).encode("utf-8"))
        digest.update(b"\0")
        code = str(files[name]).replace("\r\n", "\n")
        digest.update(code.encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()

# P-388 / P-389 (S-1): reuse a journalled canonical blueprint on re-entry.
BLUEPRINT_RESUME_ENABLED = True
# P-388 / P-389 (S-2): per-file runtime smoke gate ("off" | "observe" |
# "enforce").  Observe records diagnostics without changing generation.
FILE_SMOKE_GATE = "observe"
FILE_SMOKE_TIMEOUT_SEC = 15
# P-388 / P-389 (S-3): capability-aware output-budget start.
LADDER_START_POLICY_ENABLED = True
# P-388 / P-389 (S-4): failure classes recorded for failed modules.
FILE_GENERATION_FAILURE_CLASSES = (
    "syntax_error",
    "contract_violation",
    "truncated",
    "file_smoke_failed",
    "exception",
)
_FAILURE_CLASS_BY_REASON = {
    "syntax_error": "syntax_error",
    "symbols_missing": "contract_violation",
    "signature_mismatch": "contract_violation",
    "contract_violation": "contract_violation",
    "truncated": "truncated",
    "empty": "truncated",
    "file_smoke_failed": "file_smoke_failed",
    "exception": "exception",
}
# P-388 / P-389 (S-5): schema v2 diagnostics keys.
CODEGEN_DIAG_KEYS = (
    "syntax_hoist",
    "syntax_repairs",
    "module_failures",
    "phase_timings",
    "ladder_history",
    "resume",
    "file_sizes",
    "file_smoke",
    "entry_completeness",
    "exec_fix",
    "review_rollback",
)

_FILE_SMOKE_SCRIPT = r"""
import importlib
import json
import sys

module_name, symbols_raw, generated_raw, result_path = sys.argv[1:5]
symbols = json.loads(symbols_raw)
generated = set(json.loads(generated_raw))
payload = {}
try:
    mod = importlib.import_module(module_name)
except ModuleNotFoundError as exc:
    name = str(getattr(exc, "name", "") or "")
    root = name.split(".")[0]
    status = "missing_generated" if root in generated else "missing_external"
    payload = {"status": status, "detail": f"{type(exc).__name__}: {exc}"}
except BaseException as exc:
    payload = {
        "status": "error",
        "detail": f"{type(exc).__name__}: {exc}",
    }
else:
    missing = [symbol for symbol in symbols if not hasattr(mod, symbol)]
    if missing:
        payload = {
            "status": "missing_symbols",
            "detail": "missing symbols: " + ", ".join(missing[:10]),
        }
    else:
        payload = {"status": "ok", "detail": ""}
with open(result_path, "w", encoding="utf-8") as handle:
    json.dump(payload, handle)
"""

_FUTURE_PLACEMENT_MSG = (
    "from __future__ imports must occur at the beginning of the file"
)


@dataclass(frozen=True)
class FileSmokeResult:
    """Result of one lightweight runtime smoke import (P-388 S-2)."""

    status: str  # pass | deferred | fail | skipped
    detail: str = ""
    elapsed_sec: float = 0.0


def _syntax_error(code: str, file_name: str) -> SyntaxError | None:
    """Return ``compile()``'s ``SyntaxError``, or ``None`` when code compiles."""
    try:
        compile(code, file_name, "exec")
    except SyntaxError as exc:
        return exc
    return None


def _is_docstring_node(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def _is_future_import_node(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.ImportFrom)
        and not node.level
        and node.module == "__future__"
    )


def hoist_late_future_imports(code: str) -> tuple[str, list[int]]:
    """Move top-level misplaced ``from __future__`` imports upward (S-2).

    Applies only when ``compile()`` fails with the future-placement message
    and ``ast.parse`` still succeeds.  Moves only single-line top-level
    ``ImportFrom(module="__future__")`` statements that appear after the first
    non-future statement, preserving their relative order and every other
    line byte-for-byte.  Returns ``(rewritten, moved_linenos)``; any failed
    safety check (multiline/semicolon statement, compile failure, changed
    non-future lines, non-idempotent rewrite) returns the original code and
    an empty list.
    """
    err = _syntax_error(code, "<syntax-hoist>")
    if err is None or err.msg != _FUTURE_PLACEMENT_MSG:
        return code, []
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code, []

    body = list(tree.body)
    start = 0
    doc_end: int | None = None
    if body and _is_docstring_node(body[0]):
        doc_end = int(body[0].end_lineno or body[0].lineno)
        start = 1

    leading_future_end: int | None = None
    idx = start
    while idx < len(body) and _is_future_import_node(body[idx]):
        leading_future_end = int(body[idx].end_lineno or body[idx].lineno)
        idx += 1

    misplaced: list[ast.ImportFrom] = []
    saw_other = False
    for node in body[start:]:
        if _is_future_import_node(node):
            if saw_other:
                misplaced.append(node)
            continue
        saw_other = True
    if not misplaced:
        return code, []

    lines = code.splitlines(keepends=True)
    if not lines:
        return code, []
    newline = (
        "\r\n" if any(line.endswith("\r\n") for line in lines) else "\n"
    )

    remove_idx: set[int] = set()
    moved_lines: list[str] = []
    moved_linenos: list[int] = []
    for node in misplaced:
        lineno = int(node.lineno)
        end_lineno = int(node.end_lineno or lineno)
        if end_lineno != lineno or lineno < 1 or lineno > len(lines):
            return code, []
        raw = lines[lineno - 1]
        if ";" in raw:
            return code, []
        moved_lines.append(
            raw if raw.endswith(("\n", "\r")) else raw + newline
        )
        remove_idx.add(lineno - 1)
        moved_linenos.append(lineno)

    if leading_future_end is not None:
        insert_at = leading_future_end
    elif doc_end is not None:
        insert_at = doc_end
    else:
        insert_at = 0
        for i, raw in enumerate(lines):
            if i in remove_idx:
                continue
            stripped = raw.strip()
            if stripped and not stripped.startswith("#"):
                insert_at = i
                break

    kept = [raw for i, raw in enumerate(lines) if i not in remove_idx]
    if insert_at > len(kept):
        return code, []
    rewritten = "".join(
        kept[:insert_at] + moved_lines + kept[insert_at:]
    )

    if _syntax_error(rewritten, "<syntax-hoist>") is not None:
        return code, []

    def _non_future_lines(text: str) -> list[str] | None:
        """Non-blank lines excluding every future-import node's line span.

        Line spans come from the AST so non-canonical spacing is handled
        consistently with the parser (P-386 review R-1).
        """
        try:
            parsed = ast.parse(text)
        except SyntaxError:
            return None
        future_lines: set[int] = set()
        for node in ast.walk(parsed):
            if _is_future_import_node(node):
                start = int(getattr(node, "lineno", 0) or 0)
                end = int(getattr(node, "end_lineno", start) or start)
                future_lines.update(range(start, end + 1))
        return [
            line.strip()
            for idx, line in enumerate(text.splitlines(), 1)
            if idx not in future_lines and line.strip()
        ]

    original_lines = _non_future_lines(code)
    rewritten_lines = _non_future_lines(rewritten)
    if (
        original_lines is None
        or rewritten_lines is None
        or original_lines != rewritten_lines
    ):
        return code, []

    # Idempotence is structural: ``rewritten`` compiles, so a second call
    # has no trigger and returns it unchanged (covered by tests; P-386 review
    # R-3 removed the unreachable recursive re-check).
    return rewritten, moved_linenos


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


def _compose_module_prompt_parts(
    base_user: str, contract_block: str = "", overlay: str = "",
) -> str:
    """B-35 P1 (P-358): append optional blocks in a fixed order.

    Contract first, then skills.  When both are empty the input is returned
    unchanged, which keeps the pre-P-358 prompt byte-identical.
    """
    extra = ""
    if contract_block:
        extra += "\n\n" + contract_block
    if overlay:
        extra += "\n\n" + overlay
    return base_user + extra if extra else base_user


def _blueprint_inputs_digest(topic: str, exp_plan: str, metric: str) -> str:
    """Inputs that determine the blueprint (B-33 L2 minimal set)."""
    from researchclaw.pipeline.step_journal import hash_text

    return hash_text("\n---\n".join([str(topic), str(metric), str(exp_plan or "")]))


def _failure_class_for_reason(reason: str) -> str:
    """Map a module-failure reason to the S-4 failure-class enum."""
    value = _FAILURE_CLASS_BY_REASON.get(str(reason or ""), "exception")
    return value if value in FILE_GENERATION_FAILURE_CLASSES else "exception"


def _latest_blueprint_done(
    steps: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Newest done blueprint row, scanning any variant (P-388 S-1).

    ``step_journal.last_done`` requires an exact variant match; the blueprint
    can be journalled as ``first``/``retry``/``yaml_repair``/``size_split``
    and finally ``final``, so resume scans backwards for any valid done row.
    """
    for entry in reversed(steps):
        if not isinstance(entry, dict):
            continue
        if entry.get("step_id") != "blueprint":
            continue
        if entry.get("status") != "done":
            continue
        if entry.get("truncated"):
            continue
        outputs = entry.get("outputs")
        if not isinstance(outputs, dict) or not outputs:
            continue
        return entry
    return None


def _module_import_name(file_name: str) -> str:
    """Convert a blueprint file name to an importable dotted module name."""
    rel = str(file_name or "").replace("\\", "/").lstrip("/")
    if rel.endswith(".py"):
        rel = rel[:-3]
    if rel.endswith("/__init__"):
        rel = rel[: -len("/__init__")]
    return rel.replace("/", ".")


# B-32 M1: a block-sequence item whose natural-language value ends with a
# colon is read by YAML as a mapping key with an empty value, so the
# following more-indented continuation lines fail with "could not find
# expected ':'".  Folding them into one quoted scalar keeps the text and
# makes the document parseable.
_TRAILING_COLON_ITEM = re.compile(r"^(?P<indent> *)-[ \t]+(?P<text>.*\S):[ \t]*$")
# A continuation line shaped like ``key: value`` / ``key:`` means the list item
# is a mapping, not prose (P-202 F-3).
_MAPPING_CONTINUATION_RE = re.compile(r"^[^\s:#][^:]*:(?:\s|$)")

_YAML_REPAIR_SUFFIX = (
    "\n\n---\n"
    "Your previous answer could not be parsed as YAML. Re-emit the SAME "
    "blueprint as valid YAML only.\n"
    "Rules:\n"
    "- Output exactly one ```yaml fenced block and nothing else.\n"
    "- Quote every list-item value that ends with ':' or contains ': '.\n"
    "- Keep the same keys, file names and generation_order values.\n"
)

_BLUEPRINT_COMPACT_SUFFIX = (
    "\n\n---\n"
    "Your previous blueprint was truncated by the output limit. Re-emit a "
    "COMPACT blueprint with the same schema.\n"
    "Rules:\n"
    "- Output exactly one ```yaml fenced block and nothing else.\n"
    "- Keep every file name, generation_order, symbol and signature.\n"
    "- Shorten prose: purpose/description at most 120 characters each, no "
    "rationale, no examples, no implementation notes.\n"
    "- Keep the whole answer under 20000 characters.\n"
)

_BLUEPRINT_SKELETON_SUFFIX = (
    "\n\n---\n"
    "Your previous blueprint was truncated by the output limit. Instead of "
    "re-emitting it, produce ONLY the file-list skeleton.\n"
    "Rules:\n"
    "- Output exactly one ```yaml fenced block and nothing else.\n"
    "- For every file emit ONLY: name, generation_order, dependencies, "
    "purpose (at most 80 characters), max_lines.\n"
    "- Do NOT emit classes, functions, pseudocode, signatures or prose.\n"
    "- Keep the same file set and generation_order as a full blueprint.\n"
    "- Keep the whole answer under 4000 characters.\n"
)

_BLUEPRINT_DETAIL_SUFFIX = (
    "\n\n---\n"
    "Output ONLY the per-file contract for the files listed above.\n"
    "Rules:\n"
    "- Output exactly one ```yaml fenced block and nothing else.\n"
    "- Use the same file names; no new files, no generation_order or "
    "dependencies.\n"
    "- For each file emit `classes` (name, methods with a one-line "
    "signature) and `functions` (name, signature, pseudocode of at most 3 "
    "lines) and `required_symbols` for module-level constants.\n"
    "- Keep every declared name; keep the answer under 6000 characters.\n"
)

BLUEPRINT_DETAIL_BATCH = 2
# P-393 (S-1): rollback switch + retry budget for segmented detail calls.
BLUEPRINT_DETAIL_GUARD_ENABLED = True
BLUEPRINT_DETAIL_RETRIES = 1
_BLUEPRINT_DETAIL_KEYS = ("classes", "functions", "required_symbols", "symbols")
_BLUEPRINT_DETAIL_RETRY_SUFFIX = (
    "\n\n---\n"
    "Your previous detail answer could not be parsed as YAML. Re-emit the "
    "SAME per-file contracts as valid YAML only.\n"
    "Rules:\n"
    "- Output exactly one ```yaml fenced block and nothing else.\n"
    "- Quote every signature, type and pseudocode string safely; never put "
    "raw double quotes inside unquoted YAML scalars.\n"
    "- Do not omit any file listed above.\n"
)

# P-316: when no critical row names a file, the repair used to rewrite every
# module.  A scoped defect must never spend the whole project's output budget.
MAX_UNSCOPED_REPAIR_FILES = 3

_BLUEPRINT_SIZE_SUFFIX = (


    "\n\n---\n"
    "Your previous blueprint exceeds the single-file generation budget: one "
    "answer must fit in one model response, and a file over {max_lines} lines "
    "(~{max_tokens} output tokens) is truncated by the generator.\n"
    "Oversized files:\n{offenders}\n"
    "Re-emit the SAME blueprint as valid YAML only, with those files split.\n"
    "Rules:\n"
    "- Output exactly one ```yaml fenced block and nothing else.\n"
    "- Keep every other file unchanged (name, generation_order, purpose).\n"
    "- Split each oversized file into 2+ modules of at most {max_lines} lines "
    "each (moving a class to its own module is a valid split).\n"
    "- Give every new module `max_lines` (integer <= {max_lines}).\n"
    "- Keep dependencies acyclic; imported modules come first in "
    "generation_order.\n"
)

# B-34 M4: modules whose job is wiring/formatting rather than algorithm
# design.  These get a lower thinking effort so the budget goes to code.
_MECHANICAL_FILE_HINTS = (
    "config",
    "settings",
    "constants",
    "schema",
    "types",
    "utils",
    "util",
    "cli",
    "io",
    "loader",
)

# P-238 (D-4 of arc-stage10-skeleton-generation): one model response must fit
# one file.  P-237 measured ~400 lines as the practical ceiling before output
# truncates; 12k output tokens is the token-side equivalent.  Exceeding either
# at planning time is a split signal, never a hard gate (P-210 D-6).
BLUEPRINT_MAX_FILE_LINES = 400
BLUEPRINT_MAX_OUTPUT_TOKENS = 12_000
# Estimator calibration for blueprints that omit ``max_lines``: a top-level
# unit (class/function/method) costs ~12 lines, plus the pseudocode it carries.
_ESTIMATED_LINES_PER_UNIT = 12
_ESTIMATED_FILE_OVERHEAD = 20


def _fold_trailing_colon_items(lines: list[str]) -> list[str]:
    """Fold list items whose natural-language value ends with a colon."""
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        match = _TRAILING_COLON_ITEM.match(line)
        if match is None:
            out.append(line)
            i += 1
            continue
        indent = match.group("indent")
        text = match.group("text").strip()
        if text.startswith(('"', "'")):
            out.append(line)
            i += 1
            continue
        if " " not in text:
            # A single token like ``- interface:`` is a mapping key, not prose;
            # folding it would swallow the nested mapping into a string.
            out.append(line)
            i += 1
            continue
        if ": " in text:
            # ``- name: foo bar:`` is already a ``key: value`` pair whose value
            # ends with a colon (P-202 F-3); folding would turn it into a
            # string and lose the mapping.
            out.append(line)
            i += 1
            continue

        # Collect continuation lines that belong to this item.  ``text``
        # excludes the trailing colon (the regex consumes it), so re-add it.
        j = i + 1
        folded: list[str] = [text + ":"]
        nested_sequence = False
        nested_mapping = False
        while j < len(lines):
            nxt = lines[j]
            if not nxt.strip():
                j += 1
                continue
            nxt_indent = len(nxt) - len(nxt.lstrip(" "))
            if nxt_indent <= len(indent):
                break
            body = nxt.strip()
            if body.startswith("- "):
                # A nested list is a legitimate mapping value, not prose.
                nested_sequence = True
                break
            if _MAPPING_CONTINUATION_RE.match(body):
                # ``- some key:`` followed by ``nested: value`` is a mapping
                # (P-202 F-3); folding it would destroy the structure.
                nested_mapping = True
                break
            folded.append(body)
            j += 1

        if nested_sequence or nested_mapping:
            out.append(line)
            i += 1
            continue

        escaped = " ".join(part for part in folded if part).replace('"', '\\"')
        out.append(f'{indent}- "{escaped}"')
        i = j
    return out


def _count_changed_lines(before: str, after: str) -> int:
    """Added + removed non-header lines between two versions (P-231 D-7)."""
    diff = difflib.unified_diff(
        str(before).splitlines(), str(after).splitlines(), lineterm="", n=0,
    )
    return sum(
        1
        for line in diff
        if (line.startswith("+") or line.startswith("-"))
        and not line.startswith(("+++", "---"))
    )


def _splice_continuation(partial: str, cont: Any) -> tuple[Any, bool]:
    """P-235 (C-4): merge a continuation onto the truncated prefix."""
    text = str(partial or "") + str(getattr(cont, "content", "") or "")
    still = bool(getattr(cont, "truncated", False)) or (
        getattr(cont, "finish_reason", "") == "length"
    )
    merged = SimpleNamespace(
        content=text,
        truncated=still,
        finish_reason="length" if still else "stop",
        model=str(getattr(cont, "model", "") or ""),
        prompt_tokens=int(getattr(cont, "prompt_tokens", 0) or 0),
        completion_tokens=int(getattr(cont, "completion_tokens", 0) or 0),
        total_tokens=int(getattr(cont, "total_tokens", 0) or 0),
    )
    return merged, still


def _top_level_names(code: str) -> set[str]:
    """Top-level class/function names defined by one module (P-235 C-3)."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return set()
    return {
        node.name
        for node in tree.body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _top_level_spans(code: str) -> list[tuple[str, int, int]]:
    """``(name, start_line, end_line)`` for top-level definitions (P-236 D-4)."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    return [
        (node.name, int(node.lineno), int(getattr(node, "end_lineno", node.lineno)))
        for node in tree.body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    ]


def _pseudocode_lines(value: Any) -> int:
    """Non-empty lines of every ``pseudocode`` string in a file spec (P-238)."""
    if isinstance(value, dict):
        total = 0
        for key, item in value.items():
            if key == "pseudocode":
                total += len(
                    [line for line in str(item).splitlines() if line.strip()]
                )
            else:
                total += _pseudocode_lines(item)
        return total
    if isinstance(value, list):
        return sum(_pseudocode_lines(item) for item in value)
    return 0


def _declared_units(file_spec: dict[str, Any]) -> int:
    """Top-level units a blueprint promises for one file (P-238)."""
    units = 0
    for key in ("classes", "functions"):
        items = file_spec.get(key)
        if not isinstance(items, list):
            continue
        units += sum(1 for item in items if isinstance(item, (dict, str)))
        for item in items:
            if not isinstance(item, dict):
                continue
            methods = item.get("methods")
            if isinstance(methods, list):
                units += sum(1 for m in methods if isinstance(m, (dict, str)))
    methods = file_spec.get("methods")
    if isinstance(methods, list):
        units += sum(1 for item in methods if isinstance(item, (dict, str)))
    for key in ("symbols", "required_symbols"):
        items = file_spec.get(key)
        if isinstance(items, list):
            units += len(items)
    return units


def _estimate_module_lines(file_spec: dict[str, Any]) -> int:
    """Estimated line count for one blueprint module (P-238).

    A declared ``max_lines`` is the model's own estimate and wins; otherwise
    the promise is priced from its class/function/method count plus the
    pseudocode attached to them.
    """
    explicit = file_spec.get("max_lines")
    try:
        if explicit is not None:
            return max(1, int(explicit))
    except (TypeError, ValueError):
        pass
    return max(
        1,
        _ESTIMATED_FILE_OVERHEAD
        + _ESTIMATED_LINES_PER_UNIT * _declared_units(file_spec)
        + _pseudocode_lines(file_spec),
    )


@dataclass
class SolutionNode:
    """One candidate solution in the search tree."""

    node_id: str
    files: dict[str, str]
    parent_id: str | None = None
    depth: int = 0
    # Evaluation
    runs_ok: bool = False
    returncode: int = -1
    evaluated: bool = False
    stdout: str = ""
    stderr: str = ""
    metrics: dict[str, Any] = field(default_factory=dict)
    score: float = 0.0
    generation_method: str = "initial"


@dataclass
class CodeAgentResult:
    """Final output from the code agent."""

    files: dict[str, str]
    architecture_spec: str = ""
    validation_log: list[str] = field(default_factory=list)
    total_llm_calls: int = 0
    total_sandbox_runs: int = 0
    best_score: float = 0.0
    tree_nodes_explored: int = 0
    review_rounds: int = 0


# ---------------------------------------------------------------------------
# Sandbox protocol (structural typing — no import dependency)
# ---------------------------------------------------------------------------


class _SandboxResult(Protocol):  # pragma: no cover
    returncode: int
    stdout: str
    stderr: str
    elapsed_sec: float
    metrics: dict[str, object]
    timed_out: bool


class _SandboxLike(Protocol):  # pragma: no cover
    def run_project(
        self,
        project_dir: Path,
        *,
        entry_point: str = "main.py",
        timeout_sec: int = 300,
    ) -> Any: ...


# ---------------------------------------------------------------------------
# CodeAgent
# ---------------------------------------------------------------------------


class CodeAgent:
    """Multi-phase code generation agent.

    Parameters
    ----------
    llm : LLMClient
        The language model client to use for code generation.
    prompts : PromptManager
        Manages prompt templates.
    config : CodeAgentConfig
        Agent configuration (toggles, limits, timeouts).
    stage_dir : Path
        Working directory for this stage (e.g. ``run_dir/stage-10``).
    sandbox_factory : callable, optional
        ``(ExperimentConfig, Path) -> SandboxLike``.  Required for
        Phases 2 and 3.
    experiment_config : ExperimentConfig, optional
        Passed to ``sandbox_factory`` when creating sandboxes.
    """

    def __init__(
        self,
        llm: Any,
        prompts: Any,
        config: CodeAgentConfig,
        stage_dir: Path,
        sandbox_factory: Any | None = None,
        experiment_config: Any | None = None,
        domain_profile: Any | None = None,
        code_search_result: Any | None = None,
        skills_overlay: str = "",
    ) -> None:
        self._llm = llm
        self._pm = prompts
        self._cfg = config
        self._stage_dir = stage_dir
        self._sandbox_factory = sandbox_factory
        self._exp_config = experiment_config
        self._domain_profile = domain_profile
        self._code_search_result = code_search_result
        # B-35 P1 (P-358): matched domain skills, already truncated by the
        # caller.  Empty means the prompt stays byte-identical to pre-P-358.
        self._skills_overlay = skills_overlay
        self._calls = 0
        self._runs = 0
        self._log: list[str] = []
        self._sandbox: _SandboxLike | None = None
        # B-32 M1: diagnostics for the single-shot fallback record.
        # P-388 S-5: schema v2 extended keys (timings/ladder/resume/sizes).
        self._codegen_diag: dict[str, Any] = {
            "phase_timings": {},
            "ladder_history": [],
            "resume": {"blueprint": {}, "files": []},
            "file_sizes": [],
        }
        # P-388 S-3: per-role sticky output-budget floors after truncation.
        self._ladder_sticky: dict[str, int] = {}
        # P-230 (B-5): provenance of the persisted blueprint.
        self._blueprint_source = "model"
        self._last_blueprint_error = ""
        # B-38 M2-A: authoritative metric stamped into every canonical blueprint.
        self._metric = ""
        # P-266: resume state, loaded once per sequential phase.
        self._journal_steps: list[dict[str, Any]] = []
        self._journal_version = ""
        self._resume_brief = ""
        self._context_budget_log: list[dict[str, Any]] = []
        # P-396 (S-3): latest sandbox/exec-fix outcome and known-good snapshot.
        self._last_exec_fix: dict[str, Any] = {
            "ran": False,
            "ok": True,
            "returncode": None,
            "iterations": 0,
            "phase": "initial",
            "snapshot": None,
            "digest": "",
        }
        self._exec_fix_phase = "initial"

    # ── Public API ────────────────────────────────────────────────────────

    def generate(
        self,
        topic: str,
        exp_plan: str,
        metric: str,
        pkg_hint: str,
        max_tokens: int = 8192,
    ) -> CodeAgentResult:
        """Execute all enabled phases and return generated files."""
        from researchclaw.pipeline.step_journal import hash_text

        t0 = time.time()
        self._metric = str(metric or "").strip()
        self._log_event("CodeAgent.generate() started")

        # Phase 1: Blueprint planning
        arch_spec = ""
        blueprint = None
        if self._cfg.architecture_planning:
            arch_spec, blueprint = self._phase1_blueprint(
                topic, exp_plan, metric,
            )
            # B-34 M6: the blueprint's metric wins over the config key — the
            # exit gate compares against the blueprint, so the entrypoint must
            # be generated with the same name.
            declared_metric = blueprint_metric(blueprint)
            if declared_metric:
                metric = declared_metric

        # Phase 2: Code generation
        nodes_explored = 0
        if self._cfg.tree_search_enabled and self._sandbox_factory:
            best, nodes_explored = self._phase3_tree_search(
                topic, exp_plan, metric, pkg_hint, arch_spec, max_tokens,
            )
        elif (
            self._cfg.sequential_generation
            and blueprint is not None
            and self._is_valid_blueprint(blueprint)
        ):
            # Sequential file generation following blueprint
            files = self._phase2_sequential_generate(
                topic, exp_plan, metric, pkg_hint, arch_spec, blueprint,
            )
            # Hard validation gates (E-03)
            if self._cfg.hard_validation:
                files = self._hard_validate_and_repair(
                    files, topic, exp_plan, metric, pkg_hint, arch_spec,
                )
            # Exec-fix loop
            files = self._exec_fix_loop(files)
            _exec_ok = (
                self._exec_fix_ok_or_legacy()
                if REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED
                else True
            )
            if (
                REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED
                and self._last_exec_fix.get("ran")
            ):
                self._codegen_diag["exec_fix"] = {
                    "ran": bool(self._last_exec_fix.get("ran")),
                    "ok": bool(self._last_exec_fix.get("ok")),
                    "returncode": self._last_exec_fix.get("returncode"),
                    "iterations": int(self._last_exec_fix.get("iterations") or 0),
                    "phase": self._last_exec_fix.get("phase") or "initial",
                }
            best = SolutionNode(
                node_id="sequential", files=files,
                runs_ok=_exec_ok,
                score=1.0 if files and _exec_ok else 0.0,
            )
        else:
            # Fallback: single-shot generation
            if self._cfg.sequential_generation and self._cfg.architecture_planning:
                # B-32 M1 D-7: distinguish "unparsable" from "parsed but too
                # thin".  Both used to be a single INFO line that the default
                # WARNING root level swallowed.
                reason = (
                    "blueprint_unparsable"
                    if blueprint is None
                    else "blueprint_structure_invalid"
                )
                if blueprint is None:
                    # P-230 (B-2): one repair was already attempted; without a
                    # blueprint every downstream evidence gate is blind, so
                    # fail before spending the generation budget.
                    self._record_codegen_decision(
                        fallback="fail_closed",
                        reason=reason,
                        blueprint_chars=len(arch_spec),
                    )
                    raise RuntimeError(
                        "blueprint_unparsable: "
                        + (self._last_blueprint_error or "no parsable YAML")
                    )
                logger.warning(
                    "Sequential generation requested but blueprint unusable "
                    "(%s) — falling back to single-shot",
                    reason,
                )
                self._log_event(
                    "  Sequential generation requested but blueprint "
                    f"unusable ({reason}) — falling back to single-shot"
                )
                self._record_codegen_decision(
                    fallback="single_shot",
                    reason=reason,
                    blueprint_chars=len(arch_spec),
                )
            files = self._phase2_generate_and_fix(
                topic, exp_plan, metric, pkg_hint, arch_spec, max_tokens,
            )
            if files:
                self._journal_progress_step(
                    "generate_project",
                    variant="single",
                    status="done",
                    inputs_digest=_blueprint_inputs_digest(topic, exp_plan, metric),
                    outputs={
                        name: hash_text(code) for name, code in files.items()
                    },
                )
            # Hard validation gates (E-03) for single-shot too
            if self._cfg.hard_validation and files:
                files = self._hard_validate_and_repair(
                    files, topic, exp_plan, metric, pkg_hint, arch_spec,
                )
            best = SolutionNode(
                node_id="single", files=files,
                runs_ok=bool(files), score=1.0 if files else 0.0,
            )

        # P-342: freeze the first contract-complete entrypoint before review or
        # any later repair can overwrite it.
        if best.files:
            from researchclaw.pipeline import entrypoint_checkpoint

            entrypoint_checkpoint.save(
                self._stage_dir,
                best.files.get("main.py", ""),
                source="initial",
                metric=self._metric,
                blueprint=blueprint,
            )

        # Phase 5: Review dialog (P-178: never review an empty project)
        review_rounds = 0
        if self._cfg.review_max_rounds > 0 and best.files:
            before_review = dict(best.files)
            # P-396 (S-3): only a pre-review snapshot already validated by the
            # sandbox is eligible for rollback.
            pre_review_ok = bool(
                self._last_exec_fix.get("ran") and self._last_exec_fix.get("ok")
            )
            best.files, review_rounds = self._phase4_review(
                best.files, topic, exp_plan, metric,
            )
            if best.files != before_review:
                # A review that rewrites files must not bypass the hard gates.
                self._log_event("  Review changed files — revalidating")
                if self._cfg.hard_validation:
                    best.files = self._hard_validate_and_repair(
                        best.files, topic, exp_plan, metric, pkg_hint, arch_spec,
                    )
                reviewed_files = dict(best.files)
                self._exec_fix_phase = "post_review"
                try:
                    best.files = self._exec_fix_loop(best.files)
                finally:
                    self._exec_fix_phase = "initial"
                post = dict(self._last_exec_fix)
                if (
                    REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED
                    and best.files != before_review
                    and pre_review_ok
                    and post.get("ran")
                    and not post.get("ok")
                ):
                    self._codegen_diag["review_rollback"] = {
                        "restored": True,
                        "reason": "exec_fix_failed_after_review",
                        "restored_digest": _files_digest(before_review),
                        "failed_digest": _files_digest(reviewed_files),
                        "exec_fix_iterations": int(
                            post.get("iterations") or 0
                        ),
                        "sandbox_returncode": post.get("returncode"),
                    }
                    best.files = dict(before_review)
                    best.runs_ok = True
                    best.score = 1.0
                    self._log_event(
                        "  Review rollback: exec-fix failed after review — "
                        "restored pre-review snapshot "
                        f"({len(before_review)} files)"
                    )
                elif REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED:
                    exec_ok = self._exec_fix_ok_or_legacy()
                    best.runs_ok = exec_ok
                    best.score = 1.0 if best.files and exec_ok else 0.0
                else:
                    # Rollback/score switch off: preserve the legacy score
                    # computation exactly (C-18 baseline).
                    best.score = 1.0 if best.files else 0.0
                if REVIEW_ROLLBACK_ON_EXEC_FAIL_ENABLED and post.get("ran"):
                    self._codegen_diag["exec_fix"] = {
                        "ran": bool(post.get("ran")),
                        "ok": bool(post.get("ok")),
                        "returncode": post.get("returncode"),
                        "iterations": int(post.get("iterations") or 0),
                        "phase": post.get("phase") or "post_review",
                    }

        self._write_codegen_diag_summary()
        elapsed = time.time() - t0
        self._log_event(
            f"CodeAgent.generate() done in {elapsed:.1f}s — "
            f"{self._calls} LLM calls, {self._runs} sandbox runs"
        )

        return CodeAgentResult(
            files=best.files,
            architecture_spec=arch_spec,
            validation_log=list(self._log),
            total_llm_calls=self._calls,
            total_sandbox_runs=self._runs,
            best_score=best.score,
            tree_nodes_explored=nodes_explored,
            review_rounds=review_rounds,
        )

    # ── Phase 1: Blueprint Planning ──────────────────────────────────────

    def _phase1_blueprint(
        self, topic: str, exp_plan: str, metric: str,
    ) -> tuple[str, dict[str, Any] | None]:
        """Generate a deep implementation blueprint.

        Returns (raw_yaml_str, parsed_blueprint_dict_or_None).
        """
        self._log_event("Phase 1: Blueprint planning")
        _phase1_t0 = time.perf_counter()

        sp = self._pm.sub_prompt(
            "architecture_planning",
            topic=topic,
            exp_plan=exp_plan,
            metric=metric,
        )

        # Inject domain context and code search results into blueprint prompt
        domain_context = self._build_domain_context()
        if domain_context:
            sp = type(sp)(
                system=sp.system,
                user=sp.user + "\n\n" + domain_context,
                version=getattr(sp, "version", ""),
            )
            self._log_event("  Injected domain context into blueprint prompt")

        # B-35 P1 / O-1 (P-359): the blueprint is a plan, so matched skills
        # belong there as well — Phase 2 per-file prompts already receive the
        # overlay.  Reuses the same composer so both paths stay byte-identical
        # when the overlay is empty.
        _bp_user = _compose_module_prompt_parts(sp.user, "", self._skills_overlay)
        if _bp_user != sp.user:
            sp = type(sp)(
                system=sp.system,
                user=_bp_user,
                version=getattr(sp, "version", ""),
            )
            self._log_event("  Injected matched skills into blueprint prompt")

        _inputs_digest = _blueprint_inputs_digest(topic, exp_plan, metric)
        _prompt_version = str(getattr(sp, "version", "") or "")
        # P-388 S-1: reuse the canonical blueprint when the journal and disk
        # still match — zero LLM calls on re-entry.
        _resumed = self._try_resume_blueprint(
            inputs_digest=_inputs_digest,
            prompt_version=_prompt_version,
        )
        if _resumed is not None:
            _resumed_text, _resumed_bp = _resumed
            self._codegen_diag.setdefault("phase_timings", {})[
                "phase1_sec"
            ] = round(time.perf_counter() - _phase1_t0, 3)
            self._write_codegen_diag_summary()
            self._log_event(
                "  Phase 1 resumed blueprint from steps.jsonl (digest match)"
            )
            return _resumed_text, _resumed_bp

        if LADDER_START_POLICY_ENABLED:
            _start = ladder_start_for_role(
                "blueprint",
                self._model_limits(),
                sticky_floor=self._ladder_sticky.get("blueprint", 0),
            )
        else:
            _start = (
                self._model_limits().default_output_tokens
                or DEFAULT_OUTPUT_TOKENS
            )
        resp, _budget = self._chat_with_ladder(
            sp.system, sp.user, start=_start, label="Blueprint",
            role="blueprint",
        )
        variant = "retry" if _budget != _start else "first"

        # Extract YAML block from response (tolerate an unclosed fence)
        arch_spec = resp.content
        yaml_match = re.search(r"```ya?ml\s*\n(.*?)(?:```|\Z)", arch_spec, re.DOTALL)
        if yaml_match:
            arch_spec = yaml_match.group(1).strip()

        self._log_event(f"  Blueprint spec: {len(arch_spec)} chars")

        # B-33 N-1: persist the blueprint the moment it exists.  Waiting until
        # generate() returns means a crash during Phase 2 leaves no blueprint
        # on disk, so the step journal would have no output to validate.
        self._persist_blueprint(
            arch_spec,
            variant=variant,
            inputs_digest=_inputs_digest,
            prompt_version=_prompt_version,
        )

        # Parse YAML into structured blueprint
        blueprint = self._parse_blueprint(arch_spec)
        _segmentation_needed = False
        if _budget != _start:
            if blueprint is not None:
                # P-314: the ladder escalated because the answer was truncated.
                # A 46k-char blueprint is what the downstream contracts drift
                # on, so one compact re-emission is attempted; it is adopted
                # only when it still declares at least as many files.
                compact_bp, compact_spec = self._compact_blueprint_retry(
                    sp.system, sp.user, budget=_budget,
                )
                if compact_bp is not None and len(
                    compact_bp.get("files") or [],
                ) >= len(blueprint.get("files") or []):
                    blueprint = compact_bp
                    arch_spec = compact_spec
                    self._codegen_diag["blueprint_compact_retry"] = "applied"
                    self._log_event("  Compact blueprint adopted")
                else:
                    self._codegen_diag["blueprint_compact_retry"] = "rejected"
                    _segmentation_needed = True
            else:
                _segmentation_needed = True
        if _segmentation_needed:
            # P-315: compacting still truncated or unparseable — build the
            # blueprint from a skeleton plus one detail call per file batch.
            segmented_bp, segmented_spec = self._segmented_blueprint(
                sp.system, sp.user, budget=_budget,
            )
            if segmented_bp is not None:
                blueprint = segmented_bp
                arch_spec = segmented_spec
                self._codegen_diag["blueprint_segmentation"] = "applied"
                self._log_event("  Segmented blueprint adopted")
            else:
                self._codegen_diag["blueprint_segmentation"] = "failed"
        if blueprint is None:
            # B-32 M1 D-5: one narrow "YAML only" retry before giving up on
            # the sequential path (LangChain OutputFixingParser uses
            # max_retries=1 for the same reason).
            repaired, blueprint = self._repair_blueprint_yaml(
                sp.system,
                sp.user,
                variant="yaml_repair",
                inputs_digest=_inputs_digest,
                prompt_version=_prompt_version,
            )
            if blueprint is not None:
                arch_spec = repaired
        if blueprint:
            n_files = len(blueprint.get("files", []))
            self._log_event(f"  Parsed blueprint: {n_files} files")
            # P-238 (D-4): a file that cannot fit one response is split before
            # any generation budget is spent.  Best-effort only.
            if self._cfg.sequential_generation:
                signals = self._blueprint_size_signals(blueprint)
                if signals:
                    self._codegen_diag["oversize_planned"] = signals
                    self._log_event(
                        "  Blueprint over per-file budget: "
                        + ", ".join(
                            f"{s['file']} ~{s['est_lines']}L" for s in signals
                        )
                    )
                    split_text, split_bp = self._split_oversized_blueprint(
                        sp.system,
                        sp.user,
                        signals=signals,
                        inputs_digest=_inputs_digest,
                        prompt_version=_prompt_version,
                    )
                    if split_bp is not None:
                        arch_spec, blueprint = split_text, split_bp
                        self._codegen_diag["blueprint_size_split"] = "applied"
                    else:
                        self._codegen_diag["blueprint_size_split"] = "failed"
            # P-388 S-1: canonical write + final journal row happen once after
            # compact/segmented/yaml_repair/size_split have all settled.
            self._finalize_blueprint(
                arch_spec,
                blueprint,
                inputs_digest=_inputs_digest,
                prompt_version=_prompt_version,
            )
        else:
            self._log_event("  WARNING: Could not parse blueprint YAML")

        self._codegen_diag.setdefault("phase_timings", {})[
            "phase1_sec"
        ] = round(time.perf_counter() - _phase1_t0, 3)
        self._write_codegen_diag_summary()
        return arch_spec, blueprint

    def _compact_blueprint_retry(
        self, system: str, user: str, *, budget: int,
    ) -> tuple[dict[str, Any] | None, str]:
        """P-314: ask for a compact blueprint after a truncation ladder.

        Returns ``(blueprint, yaml_text)``; ``(None, "")`` when the reply is
        truncated, unparseable or the call fails, so the caller keeps the
        original blueprint.
        """
        self._log_event("  Blueprint truncated — requesting a compact blueprint")
        try:
            resp = self._chat(
                system, user + _BLUEPRINT_COMPACT_SUFFIX, max_tokens=budget,
            )
        except Exception as exc:  # noqa: BLE001 - best effort
            logger.warning("Compact blueprint retry failed: %s", exc)
            return None, ""
        if getattr(resp, "truncated", False):
            return None, ""
        text = str(getattr(resp, "content", "") or "")
        match = re.search(r"```ya?ml\s*\n(.*?)(?:```|\Z)", text, re.DOTALL)
        spec = match.group(1).strip() if match else text.strip()
        blueprint = self._parse_blueprint(spec)
        if blueprint is None:
            return None, ""
        return blueprint, spec

    def _segmented_blueprint(
        self, system: str, user: str, *, budget: int,
    ) -> tuple[dict[str, Any] | None, str]:
        """P-315: build the blueprint as a skeleton plus per-file contracts.

        A full blueprint that truncates cannot be repaired by asking for it
        again.  The skeleton call is small enough to always fit; each detail
        call then only elaborates one or two files, so no single answer
        approaches the output limit.
        """
        self._log_event("  Blueprint truncated — switching to segmented generation")
        skeleton = self._blueprint_contract_call(
            system,
            user + _BLUEPRINT_SKELETON_SUFFIX,
            max_tokens=min(int(budget), 8192),
        )
        if skeleton is None:
            return None, ""
        files = [
            entry for entry in (skeleton.get("files") or [])
            if isinstance(entry, dict) and entry.get("name")
        ]
        if not files:
            return None, ""
        detail_failures: list[str] = []
        detail_retries = 0
        for start in range(0, len(files), BLUEPRINT_DETAIL_BATCH):
            batch = files[start:start + BLUEPRINT_DETAIL_BATCH]
            detail_prompt = (
                self._blueprint_detail_prompt(batch) + _BLUEPRINT_DETAIL_SUFFIX
            )
            detail = self._blueprint_contract_call(
                system, detail_prompt, max_tokens=8192,
            )
            if detail is None and BLUEPRINT_DETAIL_GUARD_ENABLED:
                for _ in range(max(0, BLUEPRINT_DETAIL_RETRIES)):
                    detail_retries += 1
                    detail = self._blueprint_contract_call(
                        system,
                        detail_prompt + _BLUEPRINT_DETAIL_RETRY_SUFFIX,
                        max_tokens=8192,
                    )
                    if detail is not None:
                        break
            if detail is not None:
                self._merge_blueprint_details(skeleton, detail)
            else:
                detail_failures.extend(
                    str(entry.get("name") or "") for entry in batch
                )
        missing_details = self._blueprint_missing_details(skeleton)
        detail_problem = bool(detail_failures or missing_details)
        if detail_problem:
            logger.warning(
                "Segmented blueprint details incomplete: failures=%s missing=%s",
                sorted(set(detail_failures)), missing_details,
            )
        fail_closed = detail_problem and BLUEPRINT_DETAIL_GUARD_ENABLED
        self._codegen_diag["blueprint_segmentation_detail"] = {
            "adopted": not fail_closed,
            "files": len(files),
            "detail_retries": detail_retries,
            "detail_failures": sorted(set(detail_failures)),
            "missing_files": missing_details,
        }
        if fail_closed:
            return None, ""
        if not self._is_valid_blueprint(skeleton):
            return None, ""
        import yaml

        return skeleton, yaml.safe_dump(skeleton, sort_keys=False, allow_unicode=True)

    @staticmethod
    def _blueprint_missing_details(blueprint: dict[str, Any]) -> list[str]:
        """P-393 (S-1): files with no per-file contract after segmented merge."""
        missing: list[str] = []
        for entry in blueprint.get("files") or []:
            if not isinstance(entry, dict):
                continue
            if not any(
                isinstance(entry.get(key), list) and entry.get(key)
                for key in _BLUEPRINT_DETAIL_KEYS
            ):
                missing.append(str(entry.get("name") or ""))
        return missing

    def _blueprint_contract_call(
        self, system: str, user: str, *, max_tokens: int,
    ) -> dict[str, Any] | None:
        """One segmented blueprint call; ``None`` when it cannot be used."""
        try:
            resp = self._chat(system, user, max_tokens=max_tokens)
        except Exception as exc:  # noqa: BLE001 - best effort
            logger.warning("Segmented blueprint call failed: %s", exc)
            return None
        if getattr(resp, "truncated", False):
            return None
        text = str(getattr(resp, "content", "") or "")
        match = re.search(r"```ya?ml\s*\n(.*?)(?:```|\Z)", text, re.DOTALL)
        spec = match.group(1).strip() if match else text.strip()
        return self._parse_blueprint(spec)

    @staticmethod
    def _blueprint_detail_prompt(batch: list[dict[str, Any]]) -> str:
        lines = ["Elaborate ONLY the contract of these blueprint files:"]
        for entry in batch:
            lines.append(f"- name: {entry.get('name')}")
            lines.append(f"  purpose: {entry.get('purpose') or ''}")
            lines.append(f"  max_lines: {entry.get('max_lines') or ''}")
        return "\n".join(lines)

    @staticmethod
    def _merge_blueprint_details(
        skeleton: dict[str, Any], detail: dict[str, Any],
    ) -> None:
        """Copy per-file contracts into the skeleton without touching order.

        ``generation_order`` and ``dependencies`` stay skeleton-owned: the
        detail call is explicitly told not to emit them, and a stray value
        must not reorder generation.
        """
        def _base(name: Any) -> str:
            return str(name or "").replace("\\", "/").rsplit("/", 1)[-1]

        targets = {
            _base(entry.get("name")): entry
            for entry in (skeleton.get("files") or [])
            if isinstance(entry, dict)
        }
        for entry in detail.get("files") or []:
            if not isinstance(entry, dict):
                continue
            target = targets.get(_base(entry.get("name")))
            if target is None:
                continue
            for key in ("classes", "functions", "required_symbols", "symbols"):
                value = entry.get(key)
                if isinstance(value, list) and value:
                    target[key] = value

    def _symbol_only_repair(
        self, *, file_name: str, base: str, missing: list[str], system: str,
        budget: int, violations: list[str] | None = None,
    ) -> str:
        """P-314/P-318: repair the definitions the contract still rejects.

        P-314 only appended missing names, so a mixed violation (a missing
        constant plus a wrong signature) could never be satisfied.  Names that
        already exist are now replaced in place with the corrected definition;
        missing names are appended.  Returns the merged module when it
        compiles, or ``""`` so the caller keeps the existing failure path.
        """
        names: list[str] = list(dict.fromkeys(missing))
        for item in violations or []:
            match = re.match(r"(\w+) signature ", str(item))
            if match:
                names.append(match.group(1))
        names = list(dict.fromkeys(names))
        if not names:
            return ""
        # P-346: merge whatever the model returns and ask again for the rest.
        # The previous all-or-nothing merge wasted the reply whenever one name
        # was missing (p345: three constants, two rounds, zero progress).
        merged = ""
        pending = names
        for _round in range(2):
            issue_text = "\n".join(f"- {item}" for item in (violations or []))
            prompt = (
                f"The module {file_name} violates its declared contract.\n"
                + (f"Violations:\n{issue_text}\n" if issue_text else "")
                + f"Reply with ONE python code block that defines ONLY these "
                f"top-level names: {', '.join(pending)}.\n"
                "For a function or class that already exists with the wrong "
                "signature, re-emit its COMPLETE corrected definition with the "
                "blueprint parameter list; keep the body logic unless the "
                "violation requires a change. For a missing name, emit a real "
                "module-level definition. Do not repeat the rest of the module, "
                "do not add prose, and do not use placeholders that raise."
            )
            try:
                resp = self._chat(system, prompt, max_tokens=min(int(budget), 8192))
            except Exception as exc:  # noqa: BLE001 - best effort
                logger.warning("Symbol-only repair failed for %s: %s", file_name, exc)
                return merged
            snippet = self._extract_single_file_code(resp.content, file_name)
            if not snippet:
                break
            candidate, remaining = self._merge_symbol_definitions(
                merged or base, snippet, pending,
            )
            if not candidate:
                break
            merged = candidate
            self._log_event(
                f"  {file_name}: symbol-only repair merged "
                f"{len(pending) - len(remaining)}/{len(pending)} name(s)"
            )
            pending = remaining
            if not pending:
                break
        if not merged:
            return ""
        try:
            compile(merged, file_name, "exec")
        except SyntaxError:
            return ""
        return merged

    @staticmethod
    def _merge_symbol_definitions(
        base: str, snippet: str, names: list[str],
    ) -> tuple[str, list[str]]:
        """Replace existing top-level definitions and append the new ones.

        P-346: returns ``(merged, missing)``.  Definitions the snippet does
        provide are merged even when others are absent, so a partial reply
        still makes progress; the caller asks again for ``missing``.
        """
        def _top_level(source: str) -> dict[str, tuple[int, int, str]]:
            tree = ast.parse(source)
            lines = source.splitlines(keepends=True)
            found: dict[str, tuple[int, int, str]] = {}
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                     ast.ClassDef)):
                    node_names = [node.name]
                elif isinstance(node, ast.Assign):
                    node_names = [
                        target.id for target in node.targets
                        if isinstance(target, ast.Name)
                    ]
                elif isinstance(node, ast.AnnAssign) and isinstance(
                    node.target, ast.Name,
                ):
                    node_names = [node.target.id]
                else:
                    continue
                if not node_names:
                    continue
                start = node.lineno
                if getattr(node, "decorator_list", None):
                    start = min(
                        start, min(d.lineno for d in node.decorator_list),
                    )
                end = getattr(node, "end_lineno", node.lineno)
                text = "".join(lines[start - 1:end])
                for name in node_names:
                    found[name] = (start, end, text)
            return found

        try:
            base_defs = _top_level(base)
            snippet_defs = _top_level(snippet)
        except SyntaxError:
            return "", list(names)

        available = [name for name in names if name in snippet_defs]
        missing = [name for name in names if name not in snippet_defs]
        if not available:
            return "", missing

        base_lines = base.splitlines(keepends=True)
        replacements: list[tuple[int, int, str]] = []
        appends: list[str] = []
        for name in available:
            start, end, text = snippet_defs[name]
            if not text.endswith("\n"):
                text += "\n"
            if name in base_defs:
                base_start, base_end, _ = base_defs[name]
                replacements.append((base_start, base_end, text))
            else:
                appends.append(text.rstrip("\n"))
        for start, end, text in sorted(replacements, reverse=True):
            base_lines[start - 1:end] = [text]
        merged = "".join(base_lines).rstrip()
        if appends:
            merged += "\n\n\n" + "\n\n".join(appends)
        return merged + "\n", missing

    def _repair_blueprint_yaml(
        self,
        system: str,
        user: str,
        *,
        variant: str,
        inputs_digest: str,
        prompt_version: str,
    ) -> tuple[str, dict[str, Any] | None]:
        """Ask the model to re-emit the blueprint as valid YAML (B-32 M1).

        Returns ``("", None)`` when the repair call fails or still does not
        parse, so the caller can fall back to single-shot with evidence.
        """
        self._codegen_diag["yaml_repair_attempted"] = True
        self._log_event("  Blueprint YAML invalid — requesting a YAML-only repair")
        _before_error = self._last_blueprint_error
        delta = ""
        if _before_error:
            # P-230 (B-2): delta retry — hand back the parser message and the
            # one rule that fixes this class of failure.
            delta = (
                "\n- The parser reported: "
                + _before_error
                + "\n- Quote any value containing ':' (function signatures "
                "included), e.g. signature: '(config: Config) -> dict'.\n"
            )
        try:
            resp = self._chat(
                system, user + _YAML_REPAIR_SUFFIX + delta, max_tokens=32768,
            )
        except Exception as exc:  # noqa: BLE001 - repair is best-effort
            logger.warning("Blueprint YAML repair call failed: %s", exc)
            return "", None

        text = str(getattr(resp, "content", "") or "")
        match = re.search(r"```ya?ml\s*\n(.*?)(?:```|\Z)", text, re.DOTALL)
        if match:
            repaired = match.group(1).strip()
        else:
            # P-202 (F-4): without a fence the model often prefixes prose
            # ("Sure, I fixed it."), which YAML reads as a root-level scalar
            # and rejects.  Start at the first top-level ``files:`` key.
            repaired = text.strip()
            anchor = re.search(r"^files:[ \t]*$", repaired, re.MULTILINE)
            if anchor:
                repaired = repaired[anchor.start():].strip()
        if not repaired:
            return "", None
        blueprint = self._parse_blueprint(repaired)
        if blueprint is None:
            # P-230 (B-4): the same parser error twice means retrying again
            # would repeat the same output — stop instead of looping.
            if _before_error and self._last_blueprint_error == _before_error:
                self._codegen_diag["blueprint_error_repeated"] = True
            self._log_event("  YAML repair still did not parse")
            return "", None

        self._persist_blueprint(
            repaired,
            variant=variant,
            inputs_digest=inputs_digest,
            prompt_version=prompt_version,
        )
        self._blueprint_source = "repaired"
        self._write_canonical_blueprint(blueprint)
        self._log_event("  YAML repair parsed successfully")
        return repaired, blueprint

    def _split_oversized_blueprint(
        self,
        system: str,
        user: str,
        *,
        signals: list[dict[str, Any]],
        inputs_digest: str,
        prompt_version: str,
    ) -> tuple[str, dict[str, Any] | None]:
        """Ask for one module split; keep the original on any failure (P-238).

        The split is best-effort by design: P-210 D-6 made the line budget a
        prompt hint, and P-237 D-4 only moves the size check earlier.  A
        failed or still-oversized split must leave the blueprint untouched
        rather than block generation.
        """
        self._codegen_diag["blueprint_size_split_attempted"] = True
        offenders = "\n".join(
            f"- {s['file']}: ~{s['est_lines']} lines" for s in signals
        )
        self._log_event(
            "  Blueprint over the per-file budget — requesting a module split "
            f"({len(signals)} file(s))"
        )
        try:
            resp = self._chat(
                system,
                user
                + _BLUEPRINT_SIZE_SUFFIX.format(
                    max_lines=BLUEPRINT_MAX_FILE_LINES,
                    max_tokens=BLUEPRINT_MAX_OUTPUT_TOKENS,
                    offenders=offenders,
                ),
                max_tokens=32768,
            )
        except Exception as exc:  # noqa: BLE001 - split is best-effort
            logger.warning("Blueprint size split call failed: %s", exc)
            return "", None

        text = str(getattr(resp, "content", "") or "")
        match = re.search(r"```ya?ml\s*\n(.*?)(?:```|\Z)", text, re.DOTALL)
        if match:
            repaired = match.group(1).strip()
        else:
            repaired = text.strip()
            anchor = re.search(r"^files:[ \t]*$", repaired, re.MULTILINE)
            if anchor:
                repaired = repaired[anchor.start():].strip()
        if not repaired:
            return "", None

        blueprint = self._parse_blueprint(repaired)
        if blueprint is None or not self._is_valid_blueprint(blueprint):
            self._log_event("  Blueprint split did not parse — keeping original")
            return "", None
        remaining = self._blueprint_size_signals(blueprint)
        if remaining:
            # The model ignored the cap or split the wrong module.  Keeping
            # the original is safer than shipping a rewrite that still cannot
            # fit one response.
            self._codegen_diag["oversize_after_split"] = remaining
            self._log_event(
                "  Blueprint split still oversized — keeping original"
            )
            return "", None

        self._persist_blueprint(
            repaired,
            variant="size_split",
            inputs_digest=inputs_digest,
            prompt_version=prompt_version,
        )
        self._write_canonical_blueprint(blueprint)
        self._log_event("  Blueprint split parsed successfully")
        return repaired, blueprint

    def _record_codegen_decision(
        self,
        *,
        fallback: str,
        reason: str,
        blueprint_chars: int,
    ) -> None:
        """Persist the fallback decision next to the blueprint (B-32 M1 D-4).

        Deliberately not ``decision.json``: ``_write_stage_meta`` rewrites that
        file when the stage ends, which would erase this evidence.
        """
        payload = {
            "fallback": fallback,
            "reason": reason,
            "blueprint_chars": blueprint_chars,
            "yaml_repair_attempted": bool(
                self._codegen_diag.get("yaml_repair_attempted")
            ),
            # P-230 (B-5): "model" / "canonical" / "repaired" provenance.
            "blueprint_source": self._blueprint_source,
            "blueprint_error_repeated": bool(
                self._codegen_diag.get("blueprint_error_repeated")
            ),
            "at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            self._stage_dir.mkdir(parents=True, exist_ok=True)
            path = self._stage_dir / "codegen_decision.json"
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            tmp.replace(path)
        except OSError as exc:  # noqa: BLE001 - observability must not break codegen
            logger.warning("could not record codegen decision: %s", exc)

    def _record_module_failure(
        self,
        *,
        file_name: str,
        reason: str,
        truncated: bool,
        file_spec_str: str,
        dep_code: str,
        prompt_version: str,
        model: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Journal a failed module generation (B-34 M1-b).

        Only digests are stored (I-2); the entry is ``status="failed"`` so a
        re-entry never reuses it (I-3).  Best-effort: an unwritable journal
        must not mask the real failure.  P-346 also records the concrete
        contract violations in ``module_failures.jsonl`` because the digest-only
        row made ``symbols_missing`` impossible to diagnose afterwards.
        """
        from researchclaw.pipeline.step_journal import append_step, hash_text

        self._log_event(f"  {file_name}: journalling failed module ({reason})")
        if details:
            try:
                path = Path(self._stage_dir) / "module_failures.jsonl"
                failure_class = _failure_class_for_reason(reason)
                with path.open("a", encoding="utf-8") as handle:
                    handle.write(
                        json.dumps(
                            {
                                "file": file_name,
                                "reason": reason,
                                **details,
                                "failure_class": failure_class,
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
            except Exception as exc:  # noqa: BLE001 - best effort
                logger.warning(
                    "could not record module failure details for %s: %s",
                    file_name,
                    exc,
                )
        self._write_codegen_diag_summary()
        try:
            append_step(
                self._stage_dir,
                step_id="generate_file",
                variant=file_name,
                status="failed",
                inputs_digest=hash_text(file_spec_str + "\n---\n" + dep_code),
                outputs={},
                model=model,
                truncated=truncated,
                prompt_version=prompt_version,
            )
        except Exception as exc:  # noqa: BLE001 - journal is best-effort
            logger.warning(
                "could not journal failed module %s: %s", file_name, exc,
            )

    def _journal_progress_step(
        self,
        step_id: str,
        *,
        variant: str = "",
        status: str = "done",
        inputs_digest: str = "",
        outputs: dict[str, str] | None = None,
        model: str = "",
        elapsed_sec: float = 0.0,
        prompt_version: str = "",
    ) -> None:
        """Append a progress row to ``steps.jsonl`` (B-33 ledger).

        Progress rows without outputs are intentionally not reusable
        (``should_skip`` requires a non-empty output map), so recording a
        validation round can never make a later run skip real work.
        """
        from researchclaw.pipeline.step_journal import append_step

        try:
            append_step(
                self._stage_dir,
                step_id=step_id,
                variant=variant,
                status=status,
                inputs_digest=inputs_digest,
                outputs=outputs or {},
                model=model,
                elapsed_sec=elapsed_sec,
                prompt_version=prompt_version,
            )
        except Exception as exc:  # noqa: BLE001 - journal is best-effort
            self._log_event(f"  WARNING: could not journal {step_id}: {exc}")

    @staticmethod
    def _files_digest(files: dict[str, str]) -> str:
        from researchclaw.pipeline.step_journal import hash_text

        joined = "\n---\n".join(
            f"{name}:{hash_text(code)}" for name, code in sorted(files.items())
        )
        return hash_text(joined)

    def _try_resume_blueprint(
        self, *, inputs_digest: str, prompt_version: str,
    ) -> tuple[str, dict[str, Any]] | None:
        """Reuse the canonical blueprint when journal + disk still match.

        P-388 S-1: scans every blueprint variant via ``_latest_blueprint_done``
        (``step_journal.last_done`` needs an exact variant) and validates the
        digest through ``should_skip`` before parsing.  Any failure records a
        miss reason and returns ``None`` so generation follows the old path.
        """
        def _miss(reason: str) -> None:
            self._codegen_diag.setdefault("resume", {})["blueprint"] = {
                "hit": False,
                "reason": reason,
            }
            return None

        if not BLUEPRINT_RESUME_ENABLED or not getattr(
            self._cfg, "resume_from_journal", False,
        ):
            return _miss("disabled")
        from researchclaw.pipeline import step_journal

        try:
            steps = self._journal_steps or step_journal.load_steps(
                self._stage_dir,
            )
        except Exception as exc:  # noqa: BLE001 - resume is optional
            self._log_event(
                f"  WARNING: could not read step journal: {exc}",
            )
            return _miss("no_journal")
        if not steps:
            return _miss("no_journal")
        last = _latest_blueprint_done(steps)
        if last is None:
            return _miss("no_journal")
        if not self._journal_version:
            try:
                self._journal_version = step_journal.code_version()
            except Exception:  # noqa: BLE001 - best-effort version probe
                self._journal_version = ""
        yaml_path = self._stage_dir / "architecture_spec.yaml"
        try:
            yaml_text = yaml_path.read_text(encoding="utf-8")
        except OSError:
            return _miss("missing_file")
        ok = step_journal.should_skip(
            last,
            inputs_digest=inputs_digest,
            files_on_disk={
                "architecture_spec.yaml": step_journal.hash_text(yaml_text),
            },
            code_version_value=self._journal_version or None,
            prompt_version=prompt_version,
        )
        if not ok:
            return _miss("digest_mismatch")
        try:
            import yaml

            loaded = yaml.safe_load(yaml_text)
        except Exception:  # noqa: BLE001 - invalid YAML is a cache miss
            loaded = None
        blueprint: Any = (
            loaded if isinstance(loaded, dict) and "files" in loaded else None
        )
        if blueprint is None:
            blueprint = self._parse_blueprint(yaml_text)
        if not isinstance(blueprint, dict) or not self._is_valid_blueprint(
            blueprint,
        ):
            return _miss("invalid_blueprint")
        ensure_metric_declaration(blueprint, getattr(self, "_metric", ""))
        ensure_data_entry_contract(blueprint)
        ensure_train_entry_contract(blueprint)
        ensure_monitor_entry_contract(blueprint)
        self._blueprint_source = "resumed"
        self._journal_steps = steps
        self._codegen_diag.setdefault("resume", {})["blueprint"] = {
            "hit": True,
            "reason": "digest_match",
        }
        self._write_blueprint_size(blueprint)
        return yaml_text, blueprint

    def _finalize_blueprint(
        self,
        arch_spec: str,
        blueprint: dict[str, Any],
        *,
        inputs_digest: str,
        prompt_version: str,
    ) -> None:
        """Write the canonical blueprint and append the final journal row.

        P-388 S-1: the early ``_persist_blueprint`` row protects against a
        crash, but its digest may describe raw transport YAML.  After all
        compact/segmented/repair/split steps settle, this writes the canonical
        YAML + JSON twin and journals ``variant="final"`` whose output digest
        matches the file on disk.
        """
        text = self._write_canonical_blueprint(blueprint)
        if not text:
            return
        from researchclaw.pipeline.step_journal import append_step, hash_text

        try:
            row = append_step(
                self._stage_dir,
                step_id="blueprint",
                variant="final",
                status="done",
                inputs_digest=inputs_digest,
                outputs={"architecture_spec.yaml": hash_text(text)},
                prompt_version=prompt_version,
            )
            if isinstance(self._journal_steps, list):
                self._journal_steps.append(row)
            self._journal_version = str(
                row.get("code_version") or self._journal_version
            )
        except Exception as exc:  # noqa: BLE001 - journal is best-effort
            self._log_event(
                f"  WARNING: could not append blueprint final record: {exc}",
            )
        self._write_blueprint_size(blueprint)
        self._write_codegen_diag_summary()

    def _persist_blueprint(
        self,
        arch_spec: str,
        *,
        variant: str,
        inputs_digest: str,
        prompt_version: str,
    ) -> None:
        """Atomically persist the blueprint and journal the step (B-33 N-1).

        The raw spec is written even when YAML parsing fails, so a crash during
        Phase 2 still leaves a recoverable artifact; the journal entry carries
        digests only (never the spec body), per I-4.
        """
        from researchclaw.pipeline.step_journal import append_step, hash_text

        path = self._stage_dir / "architecture_spec.yaml"
        try:
            self._stage_dir.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(arch_spec, encoding="utf-8")
            tmp.replace(path)
        except OSError as exc:  # noqa: BLE001 - persistence must not break codegen
            self._log_event(f"  WARNING: could not persist blueprint: {exc}")
            return
        try:
            append_step(
                self._stage_dir,
                step_id="blueprint",
                variant=variant,
                status="done",
                inputs_digest=inputs_digest,
                outputs={"architecture_spec.yaml": hash_text(arch_spec)},
                prompt_version=prompt_version,
            )
        except Exception:  # noqa: BLE001 - journal is best-effort
            self._log_event("  WARNING: could not append blueprint step record")

    def _write_canonical_blueprint(
        self, blueprint: dict[str, Any],
    ) -> str | None:
        """Persist the parsed blueprint as canonical YAML plus a JSON twin.

        P-230 (B-1): the model's raw YAML is only a transport format.  Dumping
        the parsed dict lets ``yaml.safe_dump`` quote every value that contains
        ``:`` — run N's ``signature: (config: Config, ...)`` broke the file that
        the gates read while the in-memory copy had parsed fine.

        Returns the canonical YAML text on success, ``None`` when writing failed.
        """
        if ensure_metric_declaration(blueprint, getattr(self, "_metric", "")):
            self._log_event(
                f"  Blueprint metric stamped: {blueprint.get('metric')!r}"
            )
        if ensure_data_entry_contract(blueprint):
            self._log_event(
                "  Probe data contract injected: module-level get_dataset(config)"
            )
        if ensure_train_entry_contract(blueprint):
            self._log_event(
                "  Probe train contract injected: module-level train_model(config, dataset)"
            )
        if ensure_monitor_entry_contract(blueprint):
            self._log_event(
                "  Probe monitor contract injected: score() + fit_calibration()/fit()"
            )
        try:
            import yaml

            text = yaml.safe_dump(
                blueprint, sort_keys=False, allow_unicode=True,
                default_flow_style=False,
            )
        except Exception as exc:  # noqa: BLE001 - persistence is best-effort
            self._log_event(f"  WARNING: could not serialize blueprint: {exc}")
            return None
        try:
            path = self._stage_dir / "architecture_spec.yaml"
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(path)
            json_path = self._stage_dir / "architecture_spec.json"
            json_tmp = json_path.with_name(json_path.name + ".tmp")
            json_tmp.write_text(
                json.dumps(blueprint, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            json_tmp.replace(json_path)
        except OSError as exc:  # noqa: BLE001
            self._log_event(f"  WARNING: could not persist blueprint: {exc}")
            return None
        if self._blueprint_source == "model":
            self._blueprint_source = "canonical"
        self._log_event(
            f"  Canonical blueprint written ({len(text)} chars, "
            f"source={self._blueprint_source})"
        )
        return text

    def _write_blueprint_size(self, blueprint: dict[str, Any]) -> None:
        """Persist planning/actual size telemetry (P-238 D-5 evidence)."""
        planned = [
            {
                "file": str(spec.get("name") or ""),
                "est_lines": _estimate_module_lines(spec),
            }
            for spec in blueprint.get("files", []) or []
            if isinstance(spec, dict)
        ]
        actual_by_file = {
            str(entry.get("file")): entry
            for entry in (self._codegen_diag.get("file_sizes") or [])
            if isinstance(entry, dict) and entry.get("file")
        }
        merged_files: list[dict[str, Any]] = []
        planned_names: set[str] = set()
        for item in planned:
            merged = dict(item)
            planned_names.add(item["file"])
            actual = actual_by_file.get(item["file"])
            if actual:
                for key in ("actual_lines", "est_tokens"):
                    if key in actual:
                        merged[key] = actual[key]
            merged_files.append(merged)
        for name, actual in actual_by_file.items():
            if name not in planned_names:
                merged_files.append(dict(actual))
        self._codegen_diag["file_sizes"] = merged_files
        payload: dict[str, Any] = {
            "max_lines": BLUEPRINT_MAX_FILE_LINES,
            "max_output_tokens": BLUEPRINT_MAX_OUTPUT_TOKENS,
            "files": merged_files,
        }
        for key in (
            "oversize_planned",
            "blueprint_size_split",
            "oversize_after_split",
            "oversize_actual",
        ):
            if key in self._codegen_diag:
                payload[key] = self._codegen_diag[key]
        try:
            self._stage_dir.mkdir(parents=True, exist_ok=True)
            path = self._stage_dir / "blueprint_size.json"
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            tmp.replace(path)
        except OSError as exc:  # noqa: BLE001 - telemetry must not break codegen
            logger.warning("could not record blueprint size telemetry: %s", exc)

    def _write_codegen_diag_summary(self) -> None:
        """Persist generation diagnostics schema v2 (P-388 S-5).

        Always written on success and failure.  ``syntax_hoist`` /
        ``syntax_repairs`` / ``module_failures`` / ``file_smoke`` stay optional
        (omitted when empty), while ``phase_timings`` / ``ladder_history`` /
        ``resume`` / ``file_sizes`` are always present.  Only digests, counters,
        paths and line numbers are stored (never prompts or code body, I-2).
        """
        diag = self._codegen_diag
        payload: dict[str, Any] = {
            "phase_timings": diag.get("phase_timings") or {},
            "ladder_history": diag.get("ladder_history") or [],
            "resume": diag.get("resume") or {"blueprint": {}, "files": []},
            "file_sizes": diag.get("file_sizes") or [],
        }
        for key in (
            "syntax_hoist",
            "syntax_repairs",
            "module_failures",
            "file_smoke",
            "blueprint_segmentation_detail",
            "entry_completeness",
            "exec_fix",
            "review_rollback",
        ):
            if diag.get(key):
                payload[key] = diag[key]
        try:
            directory = Path(self._stage_dir)
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / "codegen_diag.json"
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(
                json.dumps(
                    {"schema_version": 2, **payload},
                    indent=2,
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            tmp.replace(path)
        except OSError as exc:  # noqa: BLE001 - diagnostics must not break codegen
            logger.warning("could not record codegen diagnostics: %s", exc)

    def _build_domain_context(self) -> str:
        """Build domain-specific context for injection into prompts.

        Includes:
        - Domain profile hints (file structure, libraries, evaluation)
        - Code search results (API patterns, reference code)
        """
        parts: list[str] = []

        # Domain profile context
        if self._domain_profile is not None:
            try:
                from researchclaw.domains.prompt_adapter import get_adapter
                adapter = get_adapter(self._domain_profile)
                blueprint_ctx = adapter.get_blueprint_context()
                if blueprint_ctx:
                    parts.append(
                        "# Domain-Specific Guidance\n" + blueprint_ctx
                    )
            except Exception:
                logger.debug("Failed to get domain context", exc_info=True)

        # Code search results
        if self._code_search_result is not None:
            try:
                prompt_ctx = self._code_search_result.to_prompt_context()
                if prompt_ctx:
                    parts.append(
                        "# Reference Code from GitHub\n"
                        "The following patterns were found in relevant open-source projects. "
                        "Use them as reference for API usage and project structure.\n\n"
                        + prompt_ctx
                    )
            except Exception:
                logger.debug("Failed to get code search context", exc_info=True)

        return "\n\n".join(parts)

    def _parse_blueprint(self, yaml_text: str) -> dict[str, Any] | None:
        """Parse blueprint YAML into a structured dict.

        BUG-178: LLM often includes Python type annotations in signature
        values (e.g. ``signature: (self, name: str) -> Config``).  The
        bare ``:`` breaks YAML parsing.  We quote unquoted signature
        values before parsing.
        """
        import yaml

        # P-178: strip a leading/trailing fence left by truncated output.
        cleaned = str(yaml_text or "").strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```[A-Za-z]*[ \t]*\n?", "", cleaned, count=1)
        if cleaned.rstrip().endswith("```"):
            cleaned = cleaned.rstrip()[:-3].rstrip()
        yaml_text = cleaned

        # B-32 M1: fold list items whose prose value ends with a colon.
        yaml_text = "\n".join(_fold_trailing_colon_items(yaml_text.split("\n")))

        # Pre-process: sanitize values that contain Python type annotations,
        # unclosed quotes, or other patterns that break YAML parsing.
        import re as _bp_re
        sanitized_lines = []
        for line in yaml_text.split("\n"):
            stripped = line.lstrip()
            if not stripped or stripped.startswith("#"):
                sanitized_lines.append(line)
                continue

            # Skip lines that are pure list markers or block scalars
            if stripped.startswith(("- ", "---", "...")):
                # For list items like `- key: value`, extract after `- `
                if stripped.startswith("- ") and ":" in stripped[2:]:
                    inner = stripped[2:]
                else:
                    sanitized_lines.append(line)
                    continue
            elif ":" in stripped:
                inner = stripped
            else:
                sanitized_lines.append(line)
                continue

            # Find the YAML key separator (first `:` followed by space or EOL)
            m = _bp_re.search(r":\s", inner)
            if not m:
                sanitized_lines.append(line)
                continue

            val_part = inner[m.end():].strip()
            if not val_part:
                sanitized_lines.append(line)
                continue

            # Already properly quoted — skip
            if val_part.startswith(("'", "|", ">")):
                sanitized_lines.append(line)
                continue

            # Check if value needs quoting:
            # 1) Contains `:` or `->` (type annotations)
            # 2) Starts with `"` but doesn't end with `"` (unclosed quote)
            # 3) Contains `[` with `:` (e.g. dict[str, float])
            needs_quoting = False
            if val_part.startswith('"'):
                # Already quoted — check if properly closed
                if not val_part.endswith('"') or val_part.count('"') % 2 != 0:
                    needs_quoting = True  # unclosed or malformed quote
                else:
                    sanitized_lines.append(line)
                    continue
            elif ":" in val_part or "->" in val_part:
                needs_quoting = True

            if needs_quoting:
                # Strip any existing partial quotes, escape internal quotes
                clean = val_part.strip('"').replace('"', '\\"')
                # Remove inline comments (# ...) to avoid YAML issues
                comment_idx = clean.find("  #")
                if comment_idx >= 0:
                    clean = clean[:comment_idx].rstrip()
                indent = line[:len(line) - len(stripped)]
                prefix = stripped[:len(stripped) - len(inner)]  # e.g. "- "
                key_sep = inner[:m.end()]
                sanitized_lines.append(
                    f'{indent}{prefix}{key_sep}"{clean}"'
                )
            else:
                sanitized_lines.append(line)
        sanitized = "\n".join(sanitized_lines)

        errors: list[str] = []
        for attempt_text in (sanitized, yaml_text):
            try:
                data = yaml.safe_load(attempt_text)
                if isinstance(data, dict) and "files" in data:
                    return data
            except Exception as exc:
                errors.append(f"{type(exc).__name__}: {exc}")
        if errors:
            self._last_blueprint_error = errors[-1]
            # P-316: the sanitized pass often fails while the raw pass parses;
            # logging that intermediate failure looked like a real error on
            # every repair prompt.  Only report when both passes failed.
            self._log_event(
                f"  Blueprint YAML parse error: {errors[-1]}"
            )
        return None

    @staticmethod
    def _is_valid_blueprint(blueprint: dict[str, Any]) -> bool:
        """Check if a blueprint has the minimum required structure."""
        files = blueprint.get("files", [])
        if not files or not isinstance(files, list):
            return False
        # Need at least 2 files with generation_order
        has_order = sum(
            1 for f in files
            if isinstance(f, dict) and "generation_order" in f
        )
        return has_order >= 2

    # ── Phase 2a: Sequential File Generation ─────────────────────────────

    @staticmethod
    def _is_mechanical_module(file_name: str) -> bool:
        """Wiring/formatting modules need less reasoning than algorithms."""
        stem = file_name.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
        return any(hint in stem for hint in _MECHANICAL_FILE_HINTS)

    def _module_line_budget(self, file_spec: dict[str, Any]) -> int:
        """Line budget for one module: blueprint value, else config default."""
        raw = file_spec.get("max_lines")
        try:
            value = int(raw) if raw is not None else int(self._cfg.file_max_lines)
        except (TypeError, ValueError):
            value = int(self._cfg.file_max_lines)
        return max(40, value)

    @staticmethod
    def _blueprint_size_signals(
        blueprint: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Files whose planned size cannot fit one generation response (P-238)."""
        signals: list[dict[str, Any]] = []
        for file_spec in blueprint.get("files", []) or []:
            if not isinstance(file_spec, dict):
                continue
            name = str(file_spec.get("name") or "").strip()
            if not name:
                continue
            lines = _estimate_module_lines(file_spec)
            if lines > BLUEPRINT_MAX_FILE_LINES:
                signals.append({"file": name, "est_lines": lines})
        return signals

    def _update_file_size_entry(
        self, file_name: str, *, actual_lines: int, est_tokens: int,
    ) -> None:
        """Record actual module size in ``file_sizes`` (P-388 S-5)."""
        entries = self._codegen_diag.setdefault("file_sizes", [])
        if not isinstance(entries, list):
            entries = []
            self._codegen_diag["file_sizes"] = entries
        for entry in entries:
            if isinstance(entry, dict) and entry.get("file") == file_name:
                entry["actual_lines"] = int(actual_lines)
                entry["est_tokens"] = int(est_tokens)
                return
        entries.append({
            "file": file_name,
            "actual_lines": int(actual_lines),
            "est_tokens": int(est_tokens),
        })

    def _record_phase2_file_elapsed(
        self, file_name: str, started_perf: float,
    ) -> None:
        """Record one module's Phase 2 duration (P-388 S-5)."""
        elapsed = round(time.perf_counter() - started_perf, 3)
        timings = self._codegen_diag.setdefault("phase_timings", {})
        per_file = timings.setdefault("per_file", {})
        if isinstance(per_file, dict):
            per_file[file_name] = elapsed

    def _record_actual_module_size(self, file_name: str, code: str) -> None:
        """Flag a generated module that blew the planned budget (P-238)."""
        lines = code.count("\n") + (0 if code.endswith("\n") else 1)
        tokens = (len(code) + 3) // 4
        self._update_file_size_entry(
            file_name,
            actual_lines=len(code.splitlines()),
            est_tokens=int(len(code) / CHARS_PER_TOKEN),
        )
        if (
            lines > BLUEPRINT_MAX_FILE_LINES
            or tokens > BLUEPRINT_MAX_OUTPUT_TOKENS
        ):
            self._codegen_diag.setdefault("oversize_actual", []).append({
                "file": file_name,
                "lines": lines,
                "est_tokens": tokens,
            })

    def _thinking_extra(self, file_name: str) -> dict[str, Any]:
        """Per-module thinking controls (B-34 M4).

        Returns ``{}`` unless ``thinking_policy == "tiered"``, so the default
        stays byte-identical for providers that reject unknown body keys.
        """
        policy = str(getattr(self._cfg, "thinking_policy", "off") or "off")
        if policy != "tiered":
            return {}
        if self._is_mechanical_module(file_name):
            effort = str(
                getattr(self._cfg, "thinking_mechanical_effort", "") or ""
            )
            return {"reasoning_effort": effort} if effort else {}
        limit = int(getattr(self._cfg, "thinking_core_max_tokens", 0) or 0)
        return {"reasoning": {"max_tokens": limit}} if limit > 0 else {}

    # ── P-266: resume + prompt compression ───────────────────────────────

    def _load_resume_context(self) -> None:
        """Load the handoff brief and journal cache once per phase.

        Both are best-effort: a missing handoff or a corrupt journal must not
        stop a first run, it only disables reuse.
        """
        from researchclaw.pipeline import handoff as _handoff
        from researchclaw.pipeline import step_journal

        doc = _handoff.load_handoff(self._stage_dir)
        brief = _handoff.render_resume_brief(doc)
        self._resume_brief = brief
        if brief:
            self._log_event("  Resume brief loaded from handoff.json")
        if not getattr(self._cfg, "resume_from_journal", False):
            return
        try:
            self._journal_steps = step_journal.load_steps(self._stage_dir)
            self._journal_version = step_journal.code_version()
        except Exception as exc:  # noqa: BLE001 - reuse is optional
            self._log_event(f"  WARNING: could not load step journal: {exc}")
            self._journal_steps = []
            self._journal_version = ""

    def _try_resume_module_detailed(
        self,
        file_name: str,
        *,
        inputs_digest: str,
        prompt_version: str,
    ) -> tuple[str | None, str]:
        """Resume one module and return ``(code, reason)`` (P-388 S-4)."""
        if not getattr(self._cfg, "resume_from_journal", False):
            return None, "disabled"
        from researchclaw.pipeline import step_journal

        last = step_journal.last_done(
            self._journal_steps, "generate_file", file_name,
        )
        if last is None:
            return None, "no_done"
        path = self._stage_dir / "experiment" / file_name
        try:
            code = path.read_text(encoding="utf-8")
        except OSError:
            return None, "missing_file"
        ok = step_journal.should_skip(
            last,
            inputs_digest=inputs_digest,
            files_on_disk={file_name: step_journal.hash_text(code)},
            code_version_value=self._journal_version,
            prompt_version=prompt_version,
        )
        if not ok:
            return None, "digest_mismatch"
        return code, "digest_match"

    def _try_resume_module(
        self,
        file_name: str,
        *,
        inputs_digest: str,
        prompt_version: str,
    ) -> str | None:
        """Return the on-disk module when the journal proves it is reusable.

        ``should_skip`` requires a ``status=done`` non-truncated row, matching
        inputs/code version/prompt version, and an identical on-disk digest —
        so a changed blueprint, prompt or generator is always a cache miss.
        """
        code, _reason = self._try_resume_module_detailed(
            file_name,
            inputs_digest=inputs_digest,
            prompt_version=prompt_version,
        )
        return code

    @staticmethod
    def _compress_dependencies(
        deps: Any, code_memory: dict[str, dict[str, Any]],
    ) -> str:
        """Downgrade full dependency code to deterministic signature summaries."""
        parts: list[str] = []
        for dep in deps or []:
            if not isinstance(dep, str) or dep not in code_memory:
                continue
            parts.append(
                f"\n### {dep} (signatures only — body omitted to fit the "
                "prompt budget)\n"
                + json.dumps(
                    code_memory[dep], indent=2, ensure_ascii=False, default=str,
                )
                + "\n"
            )
        return "".join(parts) or "(no dependencies yet)"

    def _append_resume_brief(self, sp: Any) -> Any:
        """Append the fact-only resume brief once per prompt."""
        brief = self._resume_brief
        if not brief or "RESUME BRIEF" in str(getattr(sp, "user", "")):
            return sp
        return type(sp)(
            system=sp.system,
            user=sp.user + "\n\n" + brief,
            version=getattr(sp, "version", ""),
        )

    def _record_context_budget(self, entry: dict[str, Any]) -> None:
        """Persist the compression decision so a run can be audited later."""
        self._context_budget_log.append(entry)
        try:
            path = self._stage_dir / "context_budget.json"
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "events": self._context_budget_log[-50:],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            tmp.replace(path)
        except OSError:
            pass

    def _fit_module_prompt(
        self,
        sp: Any,
        *,
        file_name: str,
        deps: Any,
        code_memory: dict[str, dict[str, Any]],
        build: Any,
        arch_spec: str,
    ) -> Any:
        """Keep one module prompt inside the budget (P-266 D-5).

        Order: signatures for dependencies, then a middle-truncated blueprint.
        Still over budget afterwards is an explicit failure — never a silent
        provider-side truncation.
        """
        ratio = float(
            getattr(self._cfg, "context_compress_ratio", 0.0) or 0.0
        )
        sp = self._append_resume_brief(sp)
        if ratio <= 0:
            return sp
        budget = self._prompt_budget_chars()
        threshold = int(budget * ratio)
        before = len(sp.system) + len(sp.user)
        if before <= threshold:
            return sp

        compressed = self._compress_dependencies(deps, code_memory)
        sp = self._append_resume_brief(
            build(dep_block=compressed, blueprint_text=arch_spec)
        )
        action = "signatures"
        after = len(sp.system) + len(sp.user)
        if after > budget and arch_spec:
            overhead = max(0, after - len(arch_spec))
            allowed = max(4_000, budget - overhead)
            sp = self._append_resume_brief(
                build(
                    dep_block=compressed,
                    blueprint_text=self._middle_truncate(arch_spec, allowed),
                )
            )
            action = "signatures+blueprint_trim"
            after = len(sp.system) + len(sp.user)

        entry = {
            "file": file_name,
            "before_chars": before,
            "after_chars": after,
            "action": action,
            "budget_chars": budget,
            "threshold_chars": threshold,
        }
        self._record_context_budget(entry)
        self._log_event(
            f"  {file_name}: prompt {before}→{after} chars "
            f"({action}; budget {budget})"
        )
        if after > budget:
            raise RuntimeError(
                f"context_overflow: {file_name} prompt is {after} chars after "
                f"compression (budget {budget}) — refusing to send a truncated "
                "request"
            )
        return sp

    def _phase2_sequential_generate(
        self,
        topic: str,
        exp_plan: str,
        metric: str,
        pkg_hint: str,
        arch_spec: str,
        blueprint: dict[str, Any],
    ) -> dict[str, str]:
        """Generate files one-by-one following blueprint dependency order."""
        self._log_event("Phase 2: Sequential generation (blueprint-guided)")
        _phase2_t0 = time.perf_counter()
        self._load_resume_context()

        generated_files: dict[str, str] = {}
        code_memory: dict[str, dict[str, Any]] = {}  # CodeMem summaries

        from researchclaw.pipeline.step_journal import hash_text

        # Sort files by generation_order
        file_specs = blueprint.get("files", [])
        file_specs = [f for f in file_specs if isinstance(f, dict)]

        # Ensure generation_order exists; default to list position
        for i, fs in enumerate(file_specs):
            if "generation_order" not in fs:
                fs["generation_order"] = i + 1

        file_specs.sort(key=lambda f: f.get("generation_order", 99))

        for file_spec in file_specs:
            file_name = file_spec.get("name", "")
            if not file_name:
                continue

            self._log_event(
                f"  Generating {file_name} "
                f"(order={file_spec.get('generation_order')})"
            )
            file_t0 = time.time()
            _file_perf_t0 = time.perf_counter()

            # Build dependency context
            deps = file_spec.get("dependencies", [])
            dep_summaries = ""
            dep_code = ""

            for dep in deps:
                if isinstance(dep, str):
                    if dep in code_memory:
                        dep_summaries += (
                            f"\n### {dep} (summary)\n"
                            + json.dumps(code_memory[dep], indent=2)
                            + "\n"
                        )
                    if dep in generated_files:
                        dep_code += (
                            f"\n### {dep}\n```python\n"
                            + generated_files[dep]
                            + "\n```\n"
                        )

            if not dep_summaries:
                dep_summaries = "(no dependencies yet)"
            if not dep_code:
                dep_code = "(no dependencies yet)"

            # Generate this file via LLM
            file_spec_str = json.dumps(file_spec, indent=2, default=str)
            # B-39 M1 (P-340): contract-first generation.  The block is
            # rebuilt by ``_fit_module_prompt`` because it lives inside the
            # builder, so prompt compression cannot silently drop it.
            _contract_block = file_generation_contract_block(
                blueprint,
                file_name,
                allowed_local=[*deps, *generated_files],
                generated=generated_files,
                metric=metric,
            )

            def _build_single_file_prompt(
                *, dep_block: str, blueprint_text: str,
            ) -> Any:
                base = self._pm.sub_prompt(
                    "generate_single_file",
                    file_name=file_name,
                    file_spec=file_spec_str,
                    blueprint=blueprint_text,
                    dependency_summaries=dep_summaries,
                    dependency_code=dep_block,
                    topic=topic,
                    exp_plan=exp_plan[:4000],  # Truncate to avoid token overflow
                    pkg_hint=pkg_hint,
                )
                _user = _compose_module_prompt_parts(
                    base.user, _contract_block, self._skills_overlay,
                )
                if _user == base.user:
                    return base
                return type(base)(
                    system=base.system,
                    user=_user,
                    version=getattr(base, "version", ""),
                )

            sp = _build_single_file_prompt(
                dep_block=dep_code, blueprint_text=arch_spec,
            )
            # P-266 D-4: reuse a module the journal already records as done when
            # its inputs and the on-disk file still match.
            _resume_code, _resume_reason = self._try_resume_module_detailed(
                file_name,
                inputs_digest=hash_text(file_spec_str + "\n---\n" + dep_code),
                prompt_version=str(getattr(sp, "version", "") or ""),
            )
            self._codegen_diag.setdefault("resume", {}).setdefault(
                "files", [],
            ).append({
                "file": file_name,
                "hit": _resume_code is not None,
                "reason": _resume_reason,
            })
            if _resume_code is not None:
                generated_files[file_name] = _resume_code
                code_memory[file_name] = self._build_code_summary(
                    file_name, _resume_code,
                )
                self._record_actual_module_size(file_name, _resume_code)
                self._record_phase2_file_elapsed(file_name, _file_perf_t0)
                self._write_codegen_diag_summary()
                self._log_event(
                    f"  {file_name}: resumed from steps.jsonl (digest match)"
                )
                continue
            # P-266 D-5: deterministic compression before the provider sees an
            # over-budget prompt (never a silent truncation).
            sp = self._fit_module_prompt(
                sp,
                file_name=file_name,
                deps=deps,
                code_memory=code_memory,
                build=_build_single_file_prompt,
                arch_spec=arch_spec,
            )
            # B-34 M4: advertise a line budget and pick a thinking tier.
            _line_budget = self._module_line_budget(file_spec)
            _budget_note = (
                f"\n\nBUDGET: keep this file at or under {_line_budget} lines. "
                "If the design needs more, stop at a coherent, runnable "
                "subset rather than truncating mid-statement."
            )
            sp = type(sp)(
                system=sp.system,
                user=sp.user + _budget_note,
                version=getattr(sp, "version", ""),
            )
            _extra_body = self._thinking_extra(file_name)
            _extra_kwargs = {"extra_body": _extra_body} if _extra_body else {}
            if _extra_body:
                self._log_event(
                    f"  {file_name}: thinking tier {_extra_body}"
                )
            if LADDER_START_POLICY_ENABLED:
                _est_lines = _estimate_module_lines(file_spec)
                _est_tokens = int(
                    _est_lines
                    * BLUEPRINT_MAX_OUTPUT_TOKENS
                    / BLUEPRINT_MAX_FILE_LINES
                )
                _start = ladder_start_for_role(
                    "codegen",
                    self._model_limits(),
                    est_output_tokens=_est_tokens,
                    sticky_floor=self._ladder_sticky.get("codegen", 0),
                )
            else:
                _start = (
                    self._model_limits().default_output_tokens
                    or DEFAULT_OUTPUT_TOKENS
                )
            resp, budget = self._chat_with_ladder(
                sp.system, sp.user, start=_start,
                extra_body=_extra_body or None, label=file_name,
                role="codegen",
            )

            # Extract code from response.  M1-a closes an unterminated fence
            # before the patterns run; otherwise a complete answer that just
            # forgot the closing fence is discarded as empty.
            truncated = bool(getattr(resp, "truncated", False))
            code = self._extract_single_file_code(resp.content, file_name)
            if truncated or not code:
                # B-34 M1-b: never continue silently.  A truncated 32768
                # response is incomplete code, and an empty extraction means
                # the module does not exist — either way the remaining work
                # would end in an evidence-gate failure hours later.
                reason = "truncated" if truncated else "empty"
                self._codegen_diag.setdefault("module_failures", []).append({
                    "file": file_name,
                    "reason": reason,
                    "failure_class": _failure_class_for_reason(reason),
                    "budget_tokens": budget,
                    "response_chars": len(str(getattr(resp, "content", "") or "")),
                })
                self._record_phase2_file_elapsed(file_name, _file_perf_t0)
                self._record_module_failure(
                    file_name=file_name,
                    reason=reason,
                    truncated=truncated,
                    file_spec_str=file_spec_str,
                    dep_code=dep_code,
                    prompt_version=getattr(sp, "version", ""),
                    model=str(getattr(resp, "model", "") or ""),
                )
                if truncated:
                    message = (
                        f"{file_name}: response still truncated at {budget} "
                        "tokens (finish_reason=length)"
                    )
                else:
                    message = (
                        f"{file_name}: no code could be extracted from the "
                        "response"
                    )
                self._log_event(f"  ERROR: {message}")
                logger.error("Stage 10 module generation failed: %s", message)
                raise ModuleExtractionError(file_name=file_name, reason=reason)

            # B-34 M5 + P-279: check the symbols AND signatures the blueprint
            # declares for THIS file right after it is generated.  Name-only
            # checks let `train_model(model, X_train, y_train, config)` through
            # while the probe calls `train_model(config, dataset)`.
            declared = declared_symbols(blueprint, file_name)
            violations = file_contract_violations(blueprint, file_name, code)
            if violations:
                missing = missing_symbols(blueprint, file_name, code)
                # P-346: the model may have inlined a declared constant as a
                # signature default (``eps: float = 1e-12`` for ``EPS``).
                # Restore it deterministically before spending a repair call.
                code, _synthesized = synthesize_constant_defaults(
                    blueprint, file_name, code, missing,
                )
                if _synthesized:
                    violations = file_contract_violations(
                        blueprint, file_name, code,
                    )
                    missing = missing_symbols(blueprint, file_name, code)
                    self._log_event(
                        f"  {file_name}: restored declared constant(s) from "
                        f"signature defaults: {', '.join(_synthesized)}"
                    )
            if violations:
                self._log_event(
                    f"  {file_name}: {len(violations)} declared contract "
                    f"violation(s) ({'; '.join(violations[:3])}) — targeted repair"
                )
                repair_user = sp.user + (
                    "\n\nSYMBOL CONTRACT: the blueprint declares these names "
                    f"for this file: {', '.join(declared)}.\n"
                    "Your previous answer violates the declared contract:\n"
                    + "\n".join(f"- {item}" for item in violations)
                    + "\nRe-emit the COMPLETE file and define EVERY declared "
                    "name at the top level (no placeholders). For every "
                    "declared function, make the parameter list match the "
                    "blueprint signature exactly; do not add required "
                    "parameters."
                )
                resp2 = self._chat(
                    sp.system, repair_user, max_tokens=budget, **_extra_kwargs,
                )
                if getattr(resp2, "truncated", False) and budget < 32768:
                    resp2 = self._chat(
                        sp.system, repair_user, max_tokens=32768, **_extra_kwargs,
                    )
                code2 = self._extract_single_file_code(resp2.content, file_name)
                if code2:
                    code2, _synth2 = synthesize_constant_defaults(
                        blueprint,
                        file_name,
                        code2,
                        missing_symbols(blueprint, file_name, code2),
                    )
                    violations = file_contract_violations(
                        blueprint, file_name, code2,
                    )
                    missing = missing_symbols(blueprint, file_name, code2)
                if code2 and not violations:
                    code = code2
                    resp = resp2
                    self._log_event(
                        f"  {file_name}: contract satisfied after repair"
                    )
                else:
                    # P-314: one symbol-only round before refusing the module.
                    # Re-emitting the whole file is what just failed; asking
                    # for only the missing top-level definitions is a far
                    # smaller answer and cannot be truncated by file size.
                    _merged = self._symbol_only_repair(
                        file_name=file_name,
                        base=code2 or code,
                        missing=missing,
                        system=sp.system,
                        budget=budget,
                        violations=violations,
                    )
                    if _merged:
                        _merged, _synth3 = synthesize_constant_defaults(
                            blueprint,
                            file_name,
                            _merged,
                            missing_symbols(blueprint, file_name, _merged),
                        )
                    if _merged and not file_contract_violations(
                        blueprint, file_name, _merged,
                    ):
                        code = _merged
                        self._codegen_diag.setdefault(
                            "symbol_only_repairs", [],
                        ).append(file_name)
                        self._log_event(
                            f"  {file_name}: contract satisfied after "
                            "symbol-only repair"
                        )
                    else:
                        reason = (
                            "symbols_missing" if missing else "signature_mismatch"
                        )
                        self._codegen_diag.setdefault(
                            "module_failures", [],
                        ).append({
                            "file": file_name,
                            "reason": reason,
                            "failure_class": _failure_class_for_reason(reason),
                            "budget_tokens": budget,
                            "missing_symbols": missing[:20],
                            "contract_violations": violations[:20],
                            "symbol_only_repair": bool(_merged),
                        })
                        self._record_phase2_file_elapsed(
                            file_name, _file_perf_t0,
                        )
                        self._record_module_failure(
                            file_name=file_name,
                            reason=reason,
                            truncated=False,
                            file_spec_str=file_spec_str,
                            dep_code=dep_code,
                            prompt_version=getattr(sp, "version", ""),
                            model=str(getattr(resp2, "model", "") or ""),
                            details={
                                "missing_symbols": missing[:20],
                                "contract_violations": violations[:20],
                            },
                        )
                        message = (
                            f"{file_name}: declared contract still violated "
                            f"after repair ({'; '.join(violations[:3])})"
                        )
                        self._log_event(f"  ERROR: {message}")
                        logger.error(
                            "Stage 10 module generation failed: %s", message,
                        )
                        raise ModuleExtractionError(
                            file_name=file_name, reason=reason,
                        )

            # P-268: ast.parse accepts a misplaced ``from __future__``; only
            # compile() rejects it.  Check at the module boundary so the stage
            # fails here instead of at the exit smoke gate hours later.
            # P-386 (S-1/S-2): recover first — deterministic future hoist,
            # then at most one feedback repair round — and only then fail.
            _syntax_err = _syntax_error(code, file_name)
            if _syntax_err is not None:
                _syntax_line = int(_syntax_err.lineno or 0)
                _syntax_msg = str(_syntax_err.msg or "")
                _syntax_hoist_applied = False
                _syntax_repair_attempted = False
                if SYNTAX_HOIST_ENABLED:
                    _hoisted, _moved = hoist_late_future_imports(code)
                    if _moved and _syntax_error(_hoisted, file_name) is None:
                        self._codegen_diag.setdefault(
                            "syntax_hoist", [],
                        ).append({
                            "file": file_name,
                            "moved_lines": _moved,
                            "before_digest": hash_text(code),
                            "after_digest": hash_text(_hoisted),
                        })
                        self._log_event(
                            f"  {file_name}: hoisted misplaced future "
                            "import(s) from line(s) "
                            + ", ".join(str(n) for n in _moved)
                        )
                        code = _hoisted
                        _syntax_hoist_applied = True
                        _syntax_err = None
                if _syntax_err is not None and SYNTAX_REPAIR_ROUNDS > 0:
                    for _repair_round in range(1, SYNTAX_REPAIR_ROUNDS + 1):
                        _syntax_line = int(_syntax_err.lineno or 0)
                        _syntax_msg = str(_syntax_err.msg or "")
                        _repair_t0 = time.time()
                        repair_user = sp.user + (
                            "\n\nSYNTAX ERROR: The previous response failed to "
                            f"compile as {file_name} at line {_syntax_line}: "
                            f"{_syntax_msg}. Re-emit the COMPLETE file "
                            f"\"{file_name}\" fixing only this syntax error. "
                            "Keep every function, class, constant and behavior "
                            "intact."
                        )
                        _syntax_repair_attempted = True
                        _repair_resp = self._chat(
                            sp.system, repair_user, max_tokens=budget,
                            **_extra_kwargs,
                        )
                        _repair_truncated = bool(
                            getattr(_repair_resp, "truncated", False)
                        )
                        _repair_rungs = [int(budget)]
                        _repair_calls = 1
                        _repair_truncated_count = 1 if _repair_truncated else 0
                        if _repair_truncated and budget < 32768:
                            _repair_rungs.append(32768)
                            _repair_resp = self._chat(
                                sp.system, repair_user, max_tokens=32768,
                                **_extra_kwargs,
                            )
                            _repair_calls += 1
                            _repair_truncated = bool(
                                getattr(_repair_resp, "truncated", False)
                            )
                            if _repair_truncated:
                                _repair_truncated_count += 1
                        self._codegen_diag.setdefault(
                            "ladder_history", [],
                        ).append({
                            "label": f"{file_name}:syntax_repair",
                            "role": "repair",
                            "start": int(budget),
                            "rungs": _repair_rungs,
                            "budget": int(_repair_rungs[-1]),
                            "truncated_count": int(_repair_truncated_count),
                            "calls": int(_repair_calls),
                            "elapsed_sec": round(time.time() - _repair_t0, 3),
                        })
                        _code2 = self._extract_single_file_code(
                            _repair_resp.content, file_name,
                        )
                        if not (_code2 and not _repair_truncated):
                            continue
                        _code2, _ = synthesize_constant_defaults(
                            blueprint, file_name, _code2,
                            missing_symbols(blueprint, file_name, _code2),
                        )
                        if (
                            _syntax_error(_code2, file_name) is not None
                            or file_contract_violations(
                                blueprint, file_name, _code2,
                            )
                        ):
                            continue
                        code = _code2
                        resp = _repair_resp
                        _syntax_err = None
                        self._codegen_diag.setdefault(
                            "syntax_repairs", [],
                        ).append({
                            "file": file_name,
                            "line": _syntax_line,
                            "message": _syntax_msg,
                            "repaired": True,
                        })
                        attempt_ledger.record(
                            self._stage_dir,
                            round_no=_repair_round,
                            phase="syntax_repair",
                            files=(file_name,),
                            issues=(
                                f"line {_syntax_line}: {_syntax_msg}",
                            ),
                            outcome="repaired",
                        )
                        self._journal_progress_step(
                            "syntax_repair",
                            variant=file_name,
                            status="done",
                            inputs_digest=hash_text(
                                f"{file_name}:{_syntax_line}:"
                                f"{_syntax_msg}"
                            ),
                            model=str(
                                getattr(_repair_resp, "model", "") or ""
                            ),
                            elapsed_sec=time.time() - _repair_t0,
                            prompt_version=getattr(sp, "version", ""),
                        )
                        self._log_event(
                            f"  {file_name}: syntax error fixed after "
                            f"{_repair_round} repair round(s)"
                        )
                        break
                if _syntax_err is not None:
                    message = (
                        f"{file_name}: generated module does not compile "
                        f"(line {_syntax_line}): {_syntax_msg}"
                    )
                    self._codegen_diag.setdefault(
                        "module_failures", [],
                    ).append({
                        "file": file_name,
                        "reason": "syntax_error",
                        "failure_class": _failure_class_for_reason(
                            "syntax_error",
                        ),
                        "line": _syntax_line,
                        "repair_attempted": _syntax_repair_attempted,
                        "hoisted": _syntax_hoist_applied,
                    })
                    self._record_phase2_file_elapsed(file_name, _file_perf_t0)
                    self._record_module_failure(
                        file_name=file_name,
                        reason="syntax_error",
                        truncated=False,
                        file_spec_str=file_spec_str,
                        dep_code=dep_code,
                        prompt_version=getattr(sp, "version", ""),
                        model=str(getattr(resp, "model", "") or ""),
                        details={
                            "line": _syntax_line,
                            "message": _syntax_msg,
                            "repair_attempted": _syntax_repair_attempted,
                            "hoisted": _syntax_hoist_applied,
                        },
                    )
                    self._log_event(f"  ERROR: {message}")
                    logger.error(
                        "Stage 10 module generation failed: %s", message,
                    )
                    raise ModuleExtractionError(
                        file_name=file_name, reason="syntax_error",
                    ) from _syntax_err

            # P-395 (P-394 DESIGN S-1): a syntactically valid response can
            # still stop inside a data-entry function body (C-17: data.py
            # ended in a comment inside get_dataset with no return).  P-262
            # only ran after CodeAgent finished; check this file NOW, before
            # file_smoke/write, and spend at most one bounded single-file
            # repair.  Failure keeps the original code and leaves the P-262
            # terminal entry_contract gate authoritative (no new exit class).
            if ENTRY_COMPLETENESS_GUARD_ENABLED:
                from researchclaw.pipeline.integration_probe import (
                    check_entry_completeness as _check_entry_completeness,
                )

                _entry_issues = _check_entry_completeness({file_name: code})
                if _entry_issues:
                    _entry_record: dict[str, Any] = {
                        "file": file_name,
                        "detected": list(_entry_issues),
                        "repair_attempted": False,
                        "repaired": False,
                        "budget_tokens": int(budget),
                        "truncated": False,
                        "response_chars": 0,
                    }
                    self._codegen_diag.setdefault(
                        "entry_completeness", [],
                    ).append(_entry_record)
                    self._log_event(
                        f"  WARNING: {file_name}: entry completeness issue "
                        f"({_entry_issues[0][:120]}) — targeted single-file repair"
                    )
                    _entry_repaired = False
                    for _ec_round in range(
                        1, max(0, int(ENTRY_COMPLETENESS_REPAIR_ROUNDS)) + 1,
                    ):
                        _entry_record["repair_attempted"] = True
                        _entry_t0 = time.time()
                        _entry_issue_lines = "\n".join(
                            f"- {issue}" for issue in _entry_issues
                        )
                        _entry_user = sp.user + (
                            "\n\nINCOMPLETE ENTRY: The previous response for "
                            f"\"{file_name}\" is missing a return statement:\n"
                            f"{_entry_issue_lines}\n"
                            f"Re-emit the COMPLETE file \"{file_name}\" fixing "
                            "only this incompleteness. Keep every function, "
                            "class, constant and behavior intact. If this file "
                            "defines a data entry such as `get_dataset`, it "
                            "MUST execute a `return` statement returning a "
                            "mapping with 'X' (2-D, T>=64 rows) and 'y_next' "
                            "(length T)."
                        )
                        try:
                            _ec_resp = self._chat(
                                sp.system, _entry_user, max_tokens=budget,
                                **_extra_kwargs,
                            )
                        except Exception as exc:  # noqa: BLE001
                            _entry_record["error"] = f"{type(exc).__name__}"
                            logger.warning(
                                "Stage 10 entry completeness repair call failed "
                                "for %s: %s", file_name, exc,
                            )
                            break
                        _ec_truncated = bool(
                            getattr(_ec_resp, "truncated", False)
                        ) or str(
                            getattr(_ec_resp, "finish_reason", "") or ""
                        ) == "length"
                        _ec_rungs = [int(budget)]
                        _ec_calls = 1
                        _ec_trunc_count = 1 if _ec_truncated else 0
                        if _ec_truncated and budget < 32768:
                            _ec_rungs.append(32768)
                            _ec_resp = self._chat(
                                sp.system, _entry_user, max_tokens=32768,
                                **_extra_kwargs,
                            )
                            _ec_calls += 1
                            _ec_truncated = bool(
                                getattr(_ec_resp, "truncated", False)
                            ) or str(
                                getattr(_ec_resp, "finish_reason", "") or ""
                            ) == "length"
                            if _ec_truncated:
                                _ec_trunc_count += 1
                        _ec_budget = int(_ec_rungs[-1])
                        _entry_record["budget_tokens"] = _ec_budget
                        _entry_record["truncated"] = bool(_ec_truncated)
                        _entry_record["response_chars"] = len(
                            str(getattr(_ec_resp, "content", "") or "")
                        )
                        self._codegen_diag.setdefault(
                            "ladder_history", [],
                        ).append({
                            "label": f"{file_name}:entry_completeness_repair",
                            "role": "repair",
                            "start": int(budget),
                            "rungs": _ec_rungs,
                            "budget": _ec_budget,
                            "truncated_count": int(_ec_trunc_count),
                            "calls": int(_ec_calls),
                            "elapsed_sec": round(time.time() - _entry_t0, 3),
                        })
                        if _ec_truncated:
                            continue
                        _ec_code = self._extract_single_file_code(
                            _ec_resp.content, file_name,
                        )
                        if not _ec_code:
                            continue
                        _ec_code, _ = synthesize_constant_defaults(
                            blueprint, file_name, _ec_code,
                            missing_symbols(blueprint, file_name, _ec_code),
                        )
                        if (
                            _syntax_error(_ec_code, file_name) is not None
                            or file_contract_violations(
                                blueprint, file_name, _ec_code,
                            )
                            or _check_entry_completeness({file_name: _ec_code})
                        ):
                            continue
                        code = _ec_code
                        resp = _ec_resp
                        _entry_repaired = True
                        _entry_record["repaired"] = True
                        attempt_ledger.record(
                            self._stage_dir,
                            round_no=_ec_round,
                            phase="entry_completeness_repair",
                            files=(file_name,),
                            issues=tuple(_entry_issues),
                            outcome="repaired",
                        )
                        self._log_event(
                            f"  {file_name}: entry completeness restored after "
                            f"{_ec_round} targeted repair round(s)"
                        )
                        break
                    if not _entry_repaired:
                        logger.warning(
                            "Stage 10 entry completeness still unresolved for "
                            "%s after targeted repair — keeping original module; "
                            "P-262 entry_contract gate remains authoritative",
                            file_name,
                        )
                        self._log_event(
                            f"  WARNING: {file_name}: entry completeness not "
                            "restored; keeping original module for P-262 gate"
                        )

            # P-388 S-2: lightweight runtime smoke after compile/contract
            # gates, before the module joins generated_files.
            try:
                self._file_smoke_check(
                    file_name,
                    code,
                    generated_files=generated_files,
                    blueprint=blueprint,
                )
            except ModuleExtractionError:
                self._record_phase2_file_elapsed(file_name, _file_perf_t0)
                self._record_module_failure(
                    file_name=file_name,
                    reason="file_smoke_failed",
                    truncated=False,
                    file_spec_str=file_spec_str,
                    dep_code=dep_code,
                    prompt_version=getattr(sp, "version", ""),
                    model=str(getattr(resp, "model", "") or ""),
                )
                raise

            generated_files[file_name] = code
            self._record_actual_module_size(file_name, code)

            # B-33 L1 extension: a successful module used to be invisible in
            # steps.jsonl (only failures were journalled), so a 40-minute
            # Phase 2 looked identical to a dead run.  Progress rows carry
            # digests only (I-2).
            self._journal_progress_step(
                "generate_file",
                variant=file_name,
                status="done",
                inputs_digest=hash_text(file_spec_str + "\n---\n" + dep_code),
                outputs={file_name: hash_text(code)},
                model=str(getattr(resp, "model", "") or ""),
                elapsed_sec=time.time() - file_t0,
                prompt_version=getattr(sp, "version", ""),
            )

            # Build CodeMem summary via AST
            code_memory[file_name] = self._build_code_summary(
                file_name, code,
            )

            self._record_phase2_file_elapsed(file_name, _file_perf_t0)
            self._write_codegen_diag_summary()
            self._log_event(
                f"  {file_name}: {len(code.split(chr(10)))} lines, "
                f"{len(code_memory[file_name].get('classes', []))} classes"
            )

        # P-238: record what each module actually cost, so D-5's reopen
        # criterion has evidence from real runs.
        self._codegen_diag.setdefault("phase_timings", {})[
            "phase2_sec"
        ] = round(time.perf_counter() - _phase2_t0, 3)
        self._write_blueprint_size(blueprint)
        self._write_codegen_diag_summary()

        # Verify we have main.py
        # B-29: never promote another file to main.py — renaming config.py
        # removed the module other files import, and left Stage 12 with a
        # config-only entrypoint. Request a real entrypoint instead.
        if "main.py" not in generated_files:
            self._log_event(
                "  WARNING: No main.py generated — requesting dedicated entrypoint"
            )
            entry_t0 = time.time()
            entry = self._generate_entrypoint_file(
                topic, exp_plan, metric, generated_files,
                blueprint=blueprint,
            )
            if entry:
                generated_files["main.py"] = entry
                self._journal_progress_step(
                    "entrypoint",
                    variant="dedicated",
                    status="done",
                    inputs_digest=hash_text(topic + "\n---\n" + metric),
                    outputs={"main.py": hash_text(entry)},
                    elapsed_sec=time.time() - entry_t0,
                )
                self._log_event(
                    f"  Dedicated entrypoint generated: "
                    f"{len(entry.split(chr(10)))} lines"
                )
            else:
                self._log_event(
                    "  WARNING: dedicated entrypoint generation failed"
                )

        self._log_event(
            f"  Sequential generation complete: {len(generated_files)} files"
        )
        return generated_files

    def _generate_entrypoint_file(
        self,
        topic: str,
        exp_plan: str,
        metric: str,
        files: dict[str, str],
        max_attempts: int = 2,
        blueprint: dict[str, Any] | None = None,
    ) -> str:
        """B-29: generate ``main.py`` when sequential generation skipped it.

        B-39 M3 (P-340): after the first LLM candidate is rejected, try the
        deterministic ``synthesize_entrypoint`` driver before spending a
        second rewrite.  The B station spent two dedicated generations on
        ``main.py`` and still failed the entrypoint contract.
        """
        issues: list[str] | None = None
        system = self._pm.system("code_generation")
        for attempt in range(1, max_attempts + 1):
            budget = (
                ENTRYPOINT_MAX_TOKENS if attempt == 1
                else ENTRYPOINT_RETRY_MAX_TOKENS
            )
            user = build_entrypoint_prompt(
                topic=topic,
                metric=metric,
                files=files,
                exp_plan=exp_plan,
                previous_issues=issues,
            )
            resp = self._chat(system, user, max_tokens=budget)
            if (
                getattr(resp, "truncated", False)
                and budget < ENTRYPOINT_RETRY_MAX_TOKENS
            ):
                self._log_event(
                    f"  entrypoint attempt {attempt}: truncated — escalating"
                )
                resp = self._chat(
                    system, user, max_tokens=ENTRYPOINT_RETRY_MAX_TOKENS,
                )
            code = self._extract_single_file_code(resp.content, "main.py")
            issues = entrypoint_issues(code, metric=metric or None)
            if code.strip() and not issues:
                from researchclaw.pipeline import entrypoint_checkpoint

                entrypoint_checkpoint.save(
                    self._stage_dir,
                    code,
                    source="repair",
                    metric=self._metric,
                    blueprint=blueprint,
                )
                return code
            if attempt == 1:
                # B-39 M3: a second rewrite is expensive and the B station
                # failed it twice.  The deterministic driver is checked by the
                # same entrypoint/symbol contract before it is accepted.
                synthesized = synthesize_entrypoint(files, metric)
                if synthesized and not entrypoint_issues(
                    synthesized, metric=metric or None,
                ):
                    if blueprint is None or not missing_symbols(
                        blueprint, "main.py", synthesized,
                    ):
                        self._log_event(
                            "  entrypoint: using synthesized template before "
                            "the second rewrite"
                        )
                        return synthesized
            self._log_event(
                f"  entrypoint attempt {attempt} rejected: "
                + ("; ".join(issues) or "empty output")
            )
        return ""

    @staticmethod
    def _extract_single_file_code(content: str, expected_name: str) -> str:
        """Extract Python code from LLM response for a single file."""
        # B-34 M1-a (same fix as P-178): a complete answer may omit the
        # closing fence.  Without this, every fenced pattern below misses,
        # the raw-text fallback fails ``ast.parse``, and the module is
        # silently dropped.
        content = _close_unterminated_fence(content)

        def _clean(text: str) -> str:
            # P-268: drop a model-echoed filename line before validation.
            return _strip_leading_filename_line(text.strip(), expected_name)

        # Try to extract from ```python``` block
        m = re.search(r"```python\s*\n(.*?)```", content, re.DOTALL)
        if m and m.group(1).strip():
            return _clean(m.group(1))

        # Try ```filename:xxx.py block
        m = re.search(
            rf"```(?:filename:)?{re.escape(expected_name)}\s*\n(.*?)```",
            content, re.DOTALL,
        )
        if m and m.group(1).strip():
            return _clean(m.group(1))

        # Any other fenced block — e.g. a plain ``` with no language tag,
        # which models commonly emit even when told to skip fences entirely.
        m = re.search(r"```[^\n`]*\n(.*?)```", content, re.DOTALL)
        if m and m.group(1).strip():
            return _clean(m.group(1))

        # No fence found — only trust the raw response as code if it
        # actually parses as valid Python. Without this check, a
        # conversational reply (e.g. "Same, no change.") gets accepted
        # verbatim and silently corrupts the file.
        stripped = _clean(content)
        if stripped:
            try:
                ast.parse(stripped)
            except SyntaxError:
                return ""
            return stripped

        return ""

    @staticmethod
    def _build_code_summary(
        filename: str, code: str,
    ) -> dict[str, Any]:
        """Build a CodeMem-style compressed summary via AST analysis."""
        summary: dict[str, Any] = {
            "filename": filename,
            "classes": [],
            "functions": [],
            "imports": [],
        }

        try:
            tree = ast.parse(code)
        except SyntaxError:
            summary["parse_error"] = True
            return summary

        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                methods = []
                for n in node.body:
                    if isinstance(n, ast.FunctionDef):
                        args = [a.arg for a in n.args.args if a.arg != "self"]
                        methods.append({
                            "name": n.name,
                            "args": args,
                        })
                summary["classes"].append({
                    "name": node.name,
                    "bases": [ast.unparse(b) for b in node.bases],
                    "methods": methods,
                })
            elif isinstance(node, ast.FunctionDef) and node.col_offset == 0:
                args = [a.arg for a in node.args.args]
                summary["functions"].append({
                    "name": node.name,
                    "args": args,
                })
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                try:
                    summary["imports"].append(ast.unparse(node))
                except Exception:
                    pass

        return summary

    # ── Phase 2.5: Hard Validation Gates (E-03) ─────────────────────────

    def _hard_validate_and_repair(
        self,
        files: dict[str, str],
        topic: str,
        exp_plan: str,
        metric: str,
        pkg_hint: str,
        arch_spec: str,
    ) -> dict[str, str]:
        """Run AST-based hard validation and repair critical issues.

        Critical issues trigger targeted file regeneration.  Non-critical
        issues are logged as warnings only.
        """
        self._log_event("Phase 2.5: Hard validation gates")
        self._reject_streak: dict[tuple[str, str], int] = {}
        # P-226 (D-1) lets operators disable the repeat-rejection stop-loss;
        # the no-progress budget is the same family, so it follows the flag.
        _stop_limit = int(self._cfg.repair_stop_after_rejections or 0)
        budget = RepairBudget(
            no_progress_rounds=(
                DEFAULT_NO_PROGRESS_ROUNDS if _stop_limit > 0 else 0
            )
        )

        for attempt in range(self._cfg.hard_validation_max_repairs + 1):
            round_t0 = time.time()
            critical, warnings = self._hard_validate(files)
            # Progress-only row: the validation round completed (status reflects
            # whether critical issues remain).  Empty outputs keep it out of
            # should_skip, so it can never suppress real work.
            self._journal_progress_step(
                "hard_validation",
                variant=f"attempt-{attempt}",
                status="done" if not critical else "failed",
                inputs_digest=self._files_digest(files),
                elapsed_sec=time.time() - round_t0,
            )

            # Log warnings
            for w in warnings:
                self._log_event(f"  WARNING: {w}")

            if not critical:
                self._log_event(
                    f"  Hard validation passed "
                    f"({len(warnings)} warning(s), attempt {attempt})"
                )
                attempt_ledger.record(
                    self._stage_dir,
                    round_no=attempt,
                    phase="hard_validation",
                    files=(),
                    issues=(),
                    outcome="passed",
                )
                _write_repair_budget(
                    self._stage_dir,
                    budget.report(
                        "passed",
                        attempts=attempt,
                        max_attempts=self._cfg.hard_validation_max_repairs,
                    ),
                )
                return files

            self._log_event(
                f"  Hard validation found {len(critical)} CRITICAL issue(s) "
                f"(attempt {attempt}/{self._cfg.hard_validation_max_repairs})"
            )
            # P-240 (W-4): ledger only — these rows are never injected into a
            # later prompt (see the module docstring for why).
            attempt_ledger.record(
                self._stage_dir,
                round_no=attempt,
                phase="hard_validation",
                files=self._critical_files(critical),
                issues=critical,
                outcome="failed",
            )
            for c in critical:
                self._log_event(f"  CRITICAL: {c}")

            # P-306 (B-1/B-2): record the structured failure now; repair
            # rounds read this summary instead of repeating the same defect.
            _gate = ""
            for _c in critical:
                _gate_match = re.match(r"\[([a-z_]+)\]", str(_c))
                if _gate_match:
                    _gate = _gate_match.group(1)
                    break
            try:
                record_stage_lesson(
                    self._stage_dir.parent,
                    stage_num=10,
                    status="hard_validation_failed",
                    error="; ".join(str(_c) for _c in critical)[:600],
                    gate=_gate or "hard_validation",
                    repair_action="deterministic_then_llm",
                    source_files=sorted(self._critical_files(critical)),
                )
            except Exception:
                logger.debug("stage-10 lesson recording failed", exc_info=True)

            # P-303 (M1): the deterministic fixer already exists; run it before
            # spending a model repair round on what a codemod can resolve.
            _auto_fixed = self._apply_deterministic_fixes(files, critical)
            if _auto_fixed:
                self._log_event(
                    f"  Deterministic repair applied ({_auto_fixed} fix(es)) "
                    "— re-validating"
                )
                continue

            _budget_reason = budget.observe(
                len(critical), signatures=critical, attempt=attempt,
            )
            if _budget_reason:
                self._log_event(
                    f"  Repair budget stop ({_budget_reason}) — "
                    "proceeding with warnings"
                )
                _write_repair_budget(
                    self._stage_dir,
                    budget.report(
                        _budget_reason,
                        attempts=attempt,
                        max_attempts=self._cfg.hard_validation_max_repairs,
                    ),
                )
                attempt_ledger.record(
                    self._stage_dir,
                    round_no=attempt,
                    phase="stop_loss",
                    files=self._critical_files(critical),
                    issues=(_budget_reason,),
                    outcome="stopped",
                )
                return files

            if attempt >= self._cfg.hard_validation_max_repairs:
                self._log_event(
                    "  Max repair attempts reached — proceeding with warnings"
                )
                _write_repair_budget(
                    self._stage_dir,
                    budget.report(
                        "max_attempts",
                        attempts=attempt,
                        max_attempts=self._cfg.hard_validation_max_repairs,
                    ),
                )
                attempt_ledger.record(
                    self._stage_dir,
                    round_no=attempt,
                    phase="hard_validation",
                    files=self._critical_files(critical),
                    issues=(),
                    outcome="exhausted",
                )
                return files

            # Targeted repair: ask LLM to fix specific critical issues
            files = self._repair_critical_issues(
                files, critical, topic, exp_plan, metric, arch_spec,
                attempt=attempt,
                max_attempts=self._cfg.hard_validation_max_repairs,
            )
            stop = self._repeated_rejection()
            if stop is not None:
                name, code, count = stop
                self._log_event(
                    f"  Repeated rejection for {name} ({code} x{count}) — "
                    "stopping targeted repair"
                )
                _record_repair_trace(
                    self._stage_dir,
                    phase="agent_repair_stopped",
                    attempt=attempt,
                    max_attempts=self._cfg.hard_validation_max_repairs,
                    extra={"file": name, "reason": code, "count": count},
                )
                attempt_ledger.record(
                    self._stage_dir,
                    round_no=attempt,
                    phase="stop_loss",
                    files=(name,),
                    issues=(f"{code} x{count}",),
                    outcome="stopped",
                )
                return files

        return files

    def _apply_deterministic_fixes(
        self, files: dict[str, str], critical: list[str],
    ) -> int:
        """P-303 (M1): apply existing codemods before asking the model.

        ``auto_fix_unbound_locals`` inserts a default assignment before the
        branch that owns the only write.  It runs at stage level today, hours
        after the same finding is reported here as CRITICAL, so the model is
        asked to patch code a deterministic fixer can repair.  Only files
        named by the critical rows are touched, and the result must still
        parse.
        """
        from researchclaw.experiment.validator import (
            auto_fix_unbound_locals,
            fix_parameter_resets,
        )

        applied = 0
        targets = set(self._critical_files(critical))
        if not targets:
            # P-304: scoping rows are ``[models.py:26]``; the strict
            # ``[file.py]`` extractor returns nothing for them, so the fixer
            # used to skip every file.  Fall back to all delivered modules,
            # matching ``_repair_critical_issues``.
            targets = {name for name in files if name.endswith(".py")}
        for name in sorted(targets):
            code = files.get(name)
            if not code or not name.endswith(".py"):
                continue
            fixed, count = auto_fix_unbound_locals(code)
            if count and fixed != code and self._parses(fixed):
                code = fixed
                files[name] = fixed
                applied += count
            fixed, count = fix_parameter_resets(code)
            if count and fixed != code and self._parses(fixed):
                files[name] = fixed
                applied += count
        return applied

    @staticmethod
    def _parses(code: str) -> bool:
        try:
            ast.parse(code)
            compile(code, "<generated>", "exec")
        except SyntaxError:
            return False
        return True

    def _guard_rewrites(
        self, before: dict[str, str], after: dict[str, str],
    ) -> dict[str, str]:
        """P-317: reject a late rewrite that regresses syntax or contract.

        The review loop replaced ``data.py`` with code that did not parse and
        no longer defined seven declared symbols; the stage then blocked after
        exhausting its repairs.  ``_protect_entrypoint`` only covered
        ``main.py``; this guard covers every rewritten module and keeps the
        previous file whenever the new one is strictly worse.
        """
        try:
            from researchclaw.pipeline.codegen_evidence import load_blueprint

            blueprint = load_blueprint(self._stage_dir)
        except Exception:  # noqa: BLE001 - guard is best-effort
            blueprint = None

        protected = dict(after)
        rejected: dict[str, list[str]] = {}
        changed = {
            name for name in after if before.get(name) != after.get(name)
        }
        config_problems: dict[str, list[str]] = {}
        if changed:
            try:
                config_problems = config_contract_delta_problems(
                    before, after, changed,
                )
            except Exception:  # noqa: BLE001 - guard is best-effort
                logger.debug("config contract delta failed", exc_info=True)
                config_problems = {}
        for name, new_code in after.items():
            old_code = before.get(name)
            if old_code is None or new_code == old_code:
                continue
            reasons: list[str] = []
            if self._parses(old_code) and not self._parses(new_code):
                reasons.append("syntax_regression")
            if blueprint is not None:
                old_violations = file_contract_violations(
                    blueprint, name, old_code,
                )
                new_violations = file_contract_violations(
                    blueprint, name, new_code,
                )
                if not old_violations and new_violations:
                    reasons.append("symbol_regression")
            for item in config_problems.get(name, [])[:4]:
                reasons.append(f"config_contract_regression: {item}")
            if reasons:
                protected[name] = old_code
                rejected[name] = reasons

        if rejected:
            self._log_event(
                "  Late rewrite rejected: "
                + ", ".join(
                    f"{name} ({'/'.join(why)})"
                    for name, why in sorted(rejected.items())
                )
            )
            try:
                (self._stage_dir / "late_rewrite_guard.json").write_text(
                    json.dumps(
                        {
                            "rejected": {
                                name: {
                                    "reasons": why,
                                    "bytes_before": len(before.get(name, "")),
                                    "bytes_after": len(after.get(name, "")),
                                }
                                for name, why in sorted(rejected.items())
                            },
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
            except OSError:
                logger.debug("Could not write late_rewrite_guard.json", exc_info=True)
        return protected

    def _protect_entrypoint(
        self, before: dict[str, str], after: dict[str, str],
    ) -> dict[str, str]:
        """P-303 (M4): a review edit must not drop a valid entrypoint contract.

        p301 lost the ``__main__`` guard and ``METRIC_DEF`` at the review merge
        (``files.update(fixed)``), after the entrypoint had already passed its
        own gate.  When the previous ``main.py`` was valid and the new one is
        not, keep the previous file and record the rejection.
        """
        new_main = after.get("main.py")
        old_main = before.get("main.py")
        if not new_main or not old_main:
            return after
        _metric = getattr(self, "_metric", "") or None
        if entrypoint_issues(new_main, metric=_metric) and not entrypoint_issues(
            old_main, metric=_metric,
        ):
            self._log_event(
                "  Review edit rejected for main.py: entrypoint contract "
                "regression"
            )
            protected = dict(after)
            protected["main.py"] = old_main
            return protected
        if entrypoint_issues(new_main, metric=_metric):
            # P-342: the old copy is already broken (e.g. an earlier exec-fix
            # merge replaced it).  Fall back to the last contract-complete
            # snapshot — validated with the same delta the old main would face
            # (ADD F-4: the double basis is not optional).
            from researchclaw.pipeline import entrypoint_checkpoint
            from researchclaw.pipeline.codegen_evidence import load_blueprint

            blueprint = load_blueprint(self._stage_dir)
            loaded = entrypoint_checkpoint.load(
                self._stage_dir,
                metric=getattr(self, "_metric", ""),
                blueprint=blueprint,
            )
            if loaded is not None:
                candidate = {**after, "main.py": loaded[0]}
                problems = contract_delta_problems(
                    after, candidate, blueprint, self._metric,
                )
                if not problems:
                    self._log_event(
                        "  Review edit rejected for main.py: restored last-good "
                        "checkpoint"
                    )
                    _record_repair_trace(
                        self._stage_dir,
                        phase="entrypoint_restored",
                        file="main.py",
                        reason="restored",
                        extra={"trigger": "review_merge"},
                    )
                    protected = dict(after)
                    protected["main.py"] = loaded[0]
                    return protected
        return after

    def _merge_late_write(
        self,
        files: dict[str, str],
        incoming: dict[str, str],
        *,
        phase: str,
    ) -> dict[str, str]:
        """P-342: merge a late reply per file, rejecting only regressions.

        The p340 run lost a contract-complete ``main.py`` because the exec-fix
        fallback did ``merged.update(fixed)`` with no guard.  The three merge
        points from DESIGN §3.2 (targeted repair, exec-fix fallback, review)
        all use this method: a file that introduces a syntax, entrypoint or
        declared-symbol regression is dropped while the rest of the reply is
        still applied (whole-reply rollback would discard correct fixes).
        """
        from researchclaw.pipeline.codegen_evidence import load_blueprint

        try:
            blueprint = load_blueprint(self._stage_dir)
        except Exception:  # noqa: BLE001 - guard must never crash the agent
            blueprint = None
        merged = dict(files)
        allowed = set(files) | {"main.py"}
        for name, code in incoming.items():
            if not name.endswith(".py") or not str(code or "").strip():
                continue
            if name not in allowed:
                self._record_late_write(
                    phase=phase,
                    file=name,
                    problems=[f"undeclared_file: {name}"],
                    before_bytes=0,
                    after_bytes=len(str(code or "")),
                    reason="undeclared_file",
                )
                continue
            if merged.get(name) == code:
                continue
            candidate = {**merged, name: code}
            try:
                problems = contract_delta_problems(
                    merged, candidate, blueprint, self._metric,
                )
                config_problems = list(
                    config_contract_delta_problems(
                        merged, candidate, {name},
                    ).get(name, [])
                )
            except Exception as exc:  # noqa: BLE001 - fail safe: keep old file
                self._record_late_write(
                    phase=phase,
                    file=name,
                    problems=[f"judge_error: {exc}"],
                    before_bytes=len(str(merged.get(name, ""))),
                    after_bytes=len(str(code or "")),
                    reason="judge_error",
                )
                self._log_event(f"  {phase}: judge error for {name} — keeping old")
                continue
            all_problems = list(problems) + list(config_problems)
            if all_problems:
                self._record_late_write(
                    phase=phase,
                    file=name,
                    problems=all_problems,
                    before_bytes=len(str(merged.get(name, ""))),
                    after_bytes=len(str(code or "")),
                    reason=(
                        "config_contract_regression"
                        if config_problems
                        else "contract_regression"
                    ),
                )
                self._log_event(
                    f"  {phase}: rejected {name} "
                    f"({'; '.join(all_problems[:2])})"
                )
                continue
            merged = candidate
        return merged

    def _record_late_write(
        self,
        *,
        phase: str,
        file: str,
        problems: list[str],
        before_bytes: int,
        after_bytes: int,
        reason: str = "contract_regression",
    ) -> None:
        """Best-effort audit trail for a rejected late write (never raises)."""
        record = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "phase": str(phase),
            "file": str(file),
            "reasons": [str(item)[:300] for item in problems[:6]],
            "before_bytes": int(before_bytes),
            "after_bytes": int(after_bytes),
            "reason": str(reason),
        }
        try:
            path = self._stage_dir / "late_write_guard.json"
            rejected: list[dict[str, Any]] = []
            if path.is_file():
                try:
                    existing = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    existing = {}
                if isinstance(existing, dict):
                    rows = existing.get("rejected")
                    if isinstance(rows, list):
                        rejected = [row for row in rows if isinstance(row, dict)]
            rejected.append(record)
            path.write_text(
                json.dumps(
                    {"rejected": rejected[-20:]},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        except OSError:
            logger.debug("could not write late_write_guard.json", exc_info=True)
        _record_repair_trace(
            self._stage_dir,
            phase="late_write_rejected",
            file=str(file),
            reason=str(reason),
            extra={
                "rejected_phase": str(phase),
                "reasons": record["reasons"],
                "before_bytes": record["before_bytes"],
                "after_bytes": record["after_bytes"],
            },
        )

    @staticmethod
    def _critical_files(issues: list[str]) -> list[str]:
        """File names named by ``[file.py]`` or ``[file.py:LINE]`` rows.

        P-316: the old regex required ``.py]`` and therefore missed every
        scoping row, which carries a line suffix (``[data.py:48]``).  The
        miss escalated repairs from two files to the whole project.
        """
        names: set[str] = set()
        for issue in issues:
            match = re.match(r"\[([^\]\s:]+\.py)(?::\d+)?\]", str(issue))
            if match:
                names.add(match.group(1))
        return sorted(names)

    def _repeated_rejection(self) -> tuple[str, str, int] | None:
        """P-226 (D-1): the first (file, reason) that hit the stop limit."""
        limit = int(self._cfg.repair_stop_after_rejections or 0)
        if limit <= 0:
            return None
        for (name, code), count in sorted(self._reject_streak.items()):
            if count >= limit:
                return name, code, count
        return None

    def _hard_validate(
        self, files: dict[str, str],
    ) -> tuple[list[str], list[str]]:
        """Run AST-based checks and classify as CRITICAL or WARNING.

        Returns (critical_issues, warning_issues).
        """
        critical: list[str] = []
        warnings: list[str] = []

        from researchclaw.experiment.validator import (
            check_adjoint_grad_stacked_input,
            check_class_quality,
            check_code_complexity,
            check_api_correctness,
            check_parameter_resets,
            check_variable_scoping,
            validate_syntax,
        )

        # 1. Syntax check — always critical
        for fname, code in files.items():
            if not fname.endswith(".py"):
                continue
            syn = validate_syntax(code)
            if not syn.ok:
                for issue in syn.errors:
                    critical.append(
                        f"[{fname}] Syntax error: {issue.message} "
                        f"(line {issue.line})"
                    )

        # 2. Class quality — some are critical
        class_warns = check_class_quality(files)
        for w in class_warns:
            if "identical AST to parent" in w:
                critical.append(w)
            elif "NOT a real ablation" in w:
                critical.append(w)
            elif "creates nn.Module" in w and "inside forward()" in w:
                critical.append(w)
            elif "empty or trivial subclass" in w:
                # Critical: ablation classes must have real implementations
                critical.append(w)
            else:
                warnings.append(w)

        # 3. Code complexity — hardcoded metrics are critical
        for fname, code in files.items():
            if not fname.endswith(".py"):
                continue
            complexity_warns = check_code_complexity(code)
            for w in complexity_warns:
                if "hardcoded metric" in w.lower():
                    critical.append(f"[{fname}] {w}")
                elif "trivial computation" in w.lower():
                    critical.append(f"[{fname}] {w}")
                else:
                    warnings.append(f"[{fname}] {w}")

        # 4. API correctness — NameError-causing issues are critical
        for fname, code in files.items():
            if not fname.endswith(".py"):
                continue
            api_warns = check_api_correctness(code, fname)
            for w in api_warns:
                if "NameError" in w or "Import-usage mismatch" in w:
                    critical.append(w)
                elif "does not exist" in w:
                    critical.append(w)
                else:
                    warnings.append(w)

        # 5. Variable scoping — UnboundLocalError is critical
        for fname, code in files.items():
            if not fname.endswith(".py"):
                continue
            scope_warns = check_variable_scoping(code, fname)
            for w in scope_warns:
                if "UnboundLocalError" in w:
                    critical.append(w)
                else:
                    warnings.append(w)

        # 5b. Parameter resets — P-344: ``X = None`` at function entry
        # discards the caller's value and is always a defect.
        for fname, code in files.items():
            if not fname.endswith(".py"):
                continue
            for w in check_parameter_resets(code, fname):
                critical.append(w)

        # 5c. Adjoint gradient inputs — P-345: ``torch.stack`` creates a copy
        # that the loss never consumed, so ``autograd.grad(loss, stacked)``
        # raises "differentiated Tensor ... not used in the graph".
        for fname, code in files.items():
            if not fname.endswith(".py"):
                continue
            for w in check_adjoint_grad_stacked_input(code, fname):
                critical.append(w)

        # 6. Cross-module call sites — definite TypeError cases are critical
        # (P-303 M3: declared-vs-implemented checks never see the call site).
        for issue in call_site_issues(files):
            critical.append(issue)

        # 7. Cross-file import consistency — check local imports resolve
        known_modules = {
            fname.replace(".py", "")
            for fname in files
            if fname.endswith(".py")
        }
        for fname, code in files.items():
            if not fname.endswith(".py"):
                continue
            try:
                tree = ast.parse(code)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    mod_top = node.module.split(".")[0]
                    # Check if importing from a local module that exists
                    if mod_top in known_modules:
                        # Verify imported names exist in target file
                        target_file = f"{mod_top}.py"
                        if target_file in files and node.names:
                            target_code = files[target_file]
                            try:
                                target_tree = ast.parse(target_code)
                            except SyntaxError:
                                continue
                            exported = set()
                            for tnode in ast.walk(target_tree):
                                if isinstance(tnode, ast.ClassDef):
                                    exported.add(tnode.name)
                                elif isinstance(
                                    tnode, (ast.FunctionDef, ast.AsyncFunctionDef),
                                ):
                                    exported.add(tnode.name)
                                elif isinstance(tnode, ast.Assign):
                                    for t in tnode.targets:
                                        if isinstance(t, ast.Name):
                                            exported.add(t.id)
                                elif (
                                    isinstance(tnode, ast.AnnAssign)
                                    and isinstance(tnode.target, ast.Name)
                                    and tnode.value is not None
                                ):
                                    # `X: T = ...` binds X; `X: T` alone does not.
                                    exported.add(tnode.target.id)
                            for alias in node.names:
                                name = alias.name
                                if name != "*" and name not in exported:
                                    critical.append(
                                        f"[{fname}] ImportError: "
                                        f"'{name}' not defined in "
                                        f"'{target_file}' — will crash"
                                    )

        # 7. BUG-R41-04: main.py MUST have an `if __name__ == "__main__"` block
        #    and must call a training/experiment function — otherwise Docker runs
        #    the file and exits 0 with no output.
        main_code = files.get("main.py", "")
        if main_code:
            try:
                main_tree = ast.parse(main_code)
                has_main_guard = False
                for node in ast.walk(main_tree):
                    if isinstance(node, ast.If):
                        # Check for `if __name__ == "__main__"` pattern
                        test = node.test
                        if isinstance(test, ast.Compare):
                            left = test.left
                            if (
                                isinstance(left, ast.Name)
                                and left.id == "__name__"
                                and len(test.comparators) == 1
                            ):
                                comp = test.comparators[0]
                                if (
                                    isinstance(comp, ast.Constant)
                                    and comp.value == "__main__"
                                ):
                                    has_main_guard = True
                                    break
                if not has_main_guard:
                    critical.append(
                        "[main.py] Missing `if __name__ == \"__main__\":` block — "
                        "script will define functions/classes but never execute "
                        "training. Add a main guard that calls the experiment entry "
                        "point."
                    )
            except SyntaxError:
                pass  # Already caught by syntax check above

        return critical, warnings

    def _load_repair_blueprint(self, arch_spec: str) -> dict[str, Any] | None:
        """P-316: canonical blueprint first, raw transport YAML second.

        The raw reply can be a 48k-char YAML whose sanitized form is invalid;
        the canonical file on disk is already parsed and compact.  Falling
        back keeps behaviour for runs that have no persisted blueprint.
        """
        try:
            from researchclaw.pipeline.codegen_evidence import load_blueprint

            blueprint = load_blueprint(self._stage_dir)
        except Exception:  # noqa: BLE001 - repair must not fail on this
            blueprint = None
        if blueprint is None and arch_spec:
            blueprint = self._parse_blueprint(arch_spec)
        return blueprint

    def _repair_critical_issues(
        self,
        files: dict[str, str],
        critical_issues: list[str],
        topic: str,
        exp_plan: str,
        metric: str,
        arch_spec: str,
        *,
        attempt: int = 0,
        max_attempts: int = 0,
    ) -> dict[str, str]:
        """Ask LLM to fix critical validation issues."""
        self._log_event("  Targeted repair for critical issues")
        _record_repair_trace(
            self._stage_dir,
            phase="agent_validation_failed",
            attempt=attempt,
            max_attempts=max_attempts,
            error_summary=f"{len(critical_issues)} CRITICAL issue(s)",
            extra={"issues": [str(i)[:300] for i in critical_issues[:20]]},
        )

        # Identify which files need repair
        affected_files: set[str] = set(self._critical_files(critical_issues))
        # P-236 (D-8): an issue may name a module the project does not have
        # (renamed or flattened by the blueprint).  Treat that as project-wide
        # rather than allowing no file at all — but cap the fallback (P-316),
        # so one unscoped row cannot rewrite every module.
        if not {name for name in affected_files if name in files}:
            _all = {name for name in files if name.endswith(".py")} or set(files)
            affected_files = set(sorted(_all)[:MAX_UNSCOPED_REPAIR_FILES])
            if len(_all) > MAX_UNSCOPED_REPAIR_FILES:
                self._log_event(
                    f"  Unscoped critical issue — repairing "
                    f"{MAX_UNSCOPED_REPAIR_FILES}/{len(_all)} file(s)"
                )

        # P-228 (G-1): touched files stay complete; the rest become CodeMem
        # summaries once the raw context exceeds the budget.  P-240 (W-3):
        # the budget is derived from the model's context length, not a constant.
        function_names = extract_function_names(critical_issues)
        if function_names:
            slices = "\n\n".join(
                f"```filename:{name}\n{function_slice(files[name], function_names)}\n```"
                for name in sorted(affected_files)
                if name in files
            )
            files_ctx = slices + "\n\n" + self._format_files(
                files, keep_full=set(), budget=self._files_budget_chars(),
            )
        else:
            files_ctx = self._format_files(
                files, keep_full=affected_files, budget=self._files_budget_chars(),
            )
        issues_text = "\n".join(f"- {issue}" for issue in critical_issues)
        # P-231 (D-2): the previous prompt cut the blueprint to 4 000 chars,
        # which only covered the first module — the model was told to preserve
        # names it could not see.  A parsed symbol contract is both smaller and
        # complete.
        blueprint = self._load_repair_blueprint(arch_spec)
        contract_ctx = (
            symbol_contract_block(blueprint, files, limit_files=affected_files)
            if blueprint else ""
        ) or arch_spec[:4000]
        affected_list = ", ".join(sorted(affected_files))

        # P-236 (D-1): a file at or above 400 lines is never rewritten whole —
        # the reply would grow with the file and truncate, which is what ran
        # O–S into empty shells.  Large files switch to the edit protocol.
        _large = {
            name for name in affected_files
            if name in files
            and patch_edit.protocol_for(files[name]) == "block_edit"
        }
        if _large:
            return self._repair_by_edits(
                files,
                affected_files,
                _large,
                issues_text,
                contract_ctx,
                blueprint,
                attempt=attempt,
                max_attempts=max_attempts,
            )

        def _prompt_for(ctx: str) -> str:
            return (
                "Your generated code has CRITICAL issues that will cause "
                "runtime failures or produce invalid results. Fix ALL of them.\n\n"
                "## Critical Issues Found\n"
                f"{issues_text}\n\n"
                f"## Affected files (return ONLY these: {affected_list})\n\n"
                "## Architecture Blueprint — symbol contract\n"
                f"{contract_ctx}\n\n"
                "## Current Code\n"
                f"{ctx}\n\n"
                "## Rules\n"
                "1. Fix every critical issue listed above\n"
                "2. Ablation/variant classes MUST have different implementations "
                "from their parent — change the forward() or core method\n"
                "3. Never hardcode metric values — compute them from actual data\n"
                "4. nn.Module layers must be created in __init__(), not forward()\n"
                "5. All cross-file imports must reference names that actually exist\n"
                "6. Output ONLY the affected files listed above, each complete, "
                "in ```filename:xxx.py``` format. Do not return unchanged files.\n"
                "7. Preserve every declared class/function name and change "
                "nothing else — no reformatting, no renames, no unrelated "
                "rewrites.\n"
            )

        prompt = _prompt_for(files_ctx)
        sys_prompt = self._pm.system("code_generation")

        def _summaries_only() -> str:
            ctx = self._format_files(
                files, keep_full=set(), budget=self._files_budget_chars(),
            )
            return _prompt_for(ctx)

        # P-228 (G-3): stay below the hard cap; a prompt the provider rejects
        # is retried once with summaries only, mirroring the truncate-head
        # fallback used by Claude Code for prompt-too-long.  P-240 (W-3): the
        # cap is ``min(0.25 × context, 250k)`` tokens (≈750k chars at 1M),
        # falling back to the legacy 140k characters for unknown endpoints.
        _hard_cap = self._prompt_budget_chars()
        if len(prompt) > _hard_cap:
            self._log_event(
                "  Repair prompt over hard cap — switching to summaries only"
            )
            prompt = _summaries_only()
        try:
            resp = self._chat(sys_prompt, prompt, max_tokens=16384)
        except Exception as exc:  # noqa: BLE001 - only prompt-too-long retried
            _text = str(exc).lower()
            if "prompt" in _text and (
                "too long" in _text or "context" in _text or "maximum" in _text
            ):
                self._log_event(
                    "  Repair prompt rejected as too long — retrying with "
                    "summaries only"
                )
                prompt = _summaries_only()
                resp = self._chat(sys_prompt, prompt, max_tokens=16384)
            else:
                raise
        _continuations = 0
        if getattr(resp, "truncated", False) or (
            getattr(resp, "finish_reason", "") == "length"
        ):
            # P-235 (C-4): continue the partial reply instead of resending the
            # same prompt — run S re-sent it four times and truncated each time.
            self._log_event("  Repair response truncated — continuing")
            _partial = str(getattr(resp, "content", "") or "")
            _cont = self._chat_continued(
                sys_prompt, prompt, _partial, max_tokens=32768,
            )
            resp, _ = _splice_continuation(_partial, _cont)
            _continuations = 1

        # P-228 (G-4): still truncated after the escalation means the budget
        # is exhausted by reasoning, not by visible output.  Treat the round
        # as a rejection (so P-226 can stop it) instead of retrying silently.
        _still_truncated = bool(getattr(resp, "truncated", False)) or (
            getattr(resp, "finish_reason", "") == "length"
        )
        _split_mode = False
        _proto_meta: dict[str, Any] = {}
        if _still_truncated:
            # P-231 (D-6): the same prompt at the same size returns the same
            # truncated reply, so hammering it a third time buys nothing.
            # Split into one request per affected file instead.
            self._log_event(
                "  Repair still truncated at 32768 — splitting per affected file"
            )
            fixed, rejected_reasons = self._repair_files_individually(
                files, affected_files, issues_text, contract_ctx, blueprint,
            )
            candidates: dict[str, str] = dict(fixed)
            _split_mode = True
        else:
            # P-236 (D-9): strip fences/preamble and reject prose replies
            # before extraction — run T read a preamble as code and reported
            # ``main.py ... invalid syntax (line 1)``.
            _clean, _preamble = patch_edit.strip_reply_protocol(resp.content)
            _kind, _proto_err, _proto_meta = patch_edit.classify_reply(
                resp.content,
            )
            _proto_meta["preamble_stripped"] = bool(
                _preamble or _proto_meta.get("preamble_stripped")
            )
            if _proto_err:
                candidates = {}
                fixed, rejected_reasons = {}, {
                    name: _proto_err for name in affected_files if name in files
                }
            else:
                candidates = self._extract_files(_clean)
                if (
                    not candidates
                    and _kind == "code"
                    and len(affected_files) == 1
                    and next(iter(affected_files)) in files
                ):
                    # D-9 allows a bare code reply (first line is code) for a
                    # single affected file; the extractor only understands
                    # ``filename:`` fences.
                    candidates = {next(iter(affected_files)): _clean}
                if (
                    "main.py" not in files
                    and set(candidates) == {"main.py"}
                    and len(affected_files) == 1
                ):
                    # P-231: the extractor names a single block "main.py".  When
                    # exactly one file was affected and main.py is not part of
                    # the project, the reply belongs to that file.
                    only = next(iter(affected_files))
                    if only != "main.py":
                        rescued = _extract_named_block(_clean, only)
                        if rescued is not None:
                            candidates = {only: rescued}
                fixed, rejected_reasons = self._accept_repair_files(
                    files, candidates, blueprint, allowed=affected_files,
                )
        # P-226 (D-1): only consecutive identical failures count.  An accepted
        # fix clears the file's streak, and a new reason starts at 1, so a
        # model that keeps alternating failure modes still gets the full
        # budget instead of being stopped for the wrong cause.
        self._note_rejections(rejected_reasons)
        for name, why in sorted(rejected_reasons.items()):
            self._log_event(f"  Repair rejected {name}: {why}")
        _usage = {
            "prompt_tokens": int(getattr(resp, "prompt_tokens", 0) or 0),
            "completion_tokens": int(getattr(resp, "completion_tokens", 0) or 0),
            "total_tokens": int(getattr(resp, "total_tokens", 0) or 0),
            "finish_reason": str(getattr(resp, "finish_reason", "") or ""),
        }
        _extra: dict[str, Any] = {
            "usage": _usage,
            "summary_mode": len(files_ctx) < sum(
                len(v) for v in files.values()
            ),
            # P-236 (D-7/D-8): protocol, stripped preamble and a short reply
            # excerpt distinguish "budget", "non-compliance" and "bad anchor".
            "protocol": "whole_file",
            "response_excerpt": patch_edit.excerpt(resp.content),
            "preamble_stripped": bool(_proto_meta.get("preamble_stripped")),
        }
        if rejected_reasons:
            _extra["rejected_reasons"] = rejected_reasons
        if _split_mode:
            _extra["split_per_file"] = sorted(affected_files)
        if _continuations:
            _extra["continuations"] = _continuations
        if fixed:
            # P-231 (D-7): minimal-edit reading — how much each accepted file
            # actually changed.  A value far above the issue count means the
            # model rewrote instead of patching, which is the regression source
            # reported by the over-editing studies.
            _extra["edited_lines"] = {
                name: _count_changed_lines(files.get(name, ""), code)
                for name, code in sorted(fixed.items())
            }
        _record_repair_trace(
            self._stage_dir,
            phase="agent_repair",
            attempt=attempt,
            max_attempts=max_attempts,
            prompt=prompt,
            response=resp.content,
            model=str(getattr(resp, "model", "") or ""),
            truncated=getattr(resp, "truncated", None),
            accepted=sorted(fixed),
            rejected=sorted(set(files) - set(fixed)),
            reason=(
                "split_per_file" if _split_mode
                else "merged" if fixed
                else "rejected_all" if candidates
                else "no_extractable_file"
            ),
            extra=_extra,
        )
        if fixed:
            merged = dict(files)
            merged.update(fixed)
            self._log_event(
                f"  Repair updated {len(fixed)} file(s): "
                f"{', '.join(sorted(fixed))}"
            )
            return merged

        if candidates:
            self._log_event("  WARNING: Repair produced no usable files")
        else:
            self._log_event("  WARNING: Repair produced no extractable files")
        return files

    def _note_rejections(self, rejected: dict[str, str]) -> None:
        """P-226 streak update, excluding the D-8 noise reasons.

        An ``unaffected_file`` rejection says the model returned a file the
        issue did not name; counting it would stop repair because an unchanged
        main.py appeared in every reply (run T).
        """
        previous = getattr(self, "_reject_streak", {})
        streak: dict[tuple[str, str], int] = {}
        for name, why in rejected.items():
            code = why.split(":", 1)[0].strip()
            if code == "unaffected_file":
                continue
            key = (name, code)
            streak[key] = previous.get(key, 0) + 1
        self._reject_streak = streak

    def _repair_by_edits(
        self,
        files: dict[str, str],
        affected: set[str],
        large: set[str],
        issues_text: str,
        contract_ctx: str,
        blueprint: dict[str, Any] | None,
        *,
        attempt: int = 0,
        max_attempts: int = 0,
    ) -> dict[str, str]:
        """P-236: repair large files with anchored edits, never a rewrite.

        The reply carries ``@@EDIT`` / ``@@INSERT`` blocks (D-2/D-5).  They are
        applied in memory, each result still passes the P-222 guardrails, and
        only then is it merged (D-3).  A failed anchor is retried once with the
        current file's definition index (D-4); a second failure falls back to
        the legacy one-whole-file-per-request path (D-6).
        """
        self._log_event(
            f"  Edit-protocol repair for {', '.join(sorted(large))}"
        )
        allowed = {name for name in affected if name in files}
        shown = sorted(allowed)
        system = self._pm.system("code_generation")
        base_prompt = (
            "Your generated code has CRITICAL issues. Return ONLY edits for "
            "the files below — never rewrite a whole file.\n\n"
            "## Critical Issues\n"
            f"{issues_text}\n\n"
            "## Architecture Blueprint — symbol contract\n"
            f"{contract_ctx}\n\n"
            "## Current files (copy OLD lines verbatim from here)\n"
            + "\n\n".join(
                f"```filename:{name}\n{files[name]}\n```" for name in shown
            )
            + "\n\n## Output protocol (mandatory)\n"
            "@@EDIT <file>\n---OLD---\n<exact current lines>\n---NEW---\n"
            "<replacement>\n@@END\n\n"
            "Use `@@EDIT <file> replace_all` when the same block appears more "
            "than once. To add a missing top-level definition:\n"
            "@@INSERT <file> after=<existing top-level name>\n---NEW---\n"
            "<definition>\n@@END\n\n"
            "## Rules\n"
            "1. OLD must be copied verbatim from the current file, including "
            "indentation\n"
            "2. Each edit must cover a complete function/class or a minimal "
            "statement group — no fragments\n"
            "3. Change nothing else: no reformatting, no renames, no "
            "unrelated rewrites\n"
            "4. If no change is needed, reply exactly: NO_CHANGE\n"
        )

        accepted: dict[str, str] = {}
        rejected: dict[str, str] = {}
        edits_requested = 0
        applied_total = 0
        levels: list[str] = []
        anchor_fallbacks = 0
        excerpt_text = ""
        usage: dict[str, Any] = {}
        protocol_err = ""
        resp: Any = None
        anchor_failed = False
        anchor_events: list[dict[str, Any]] = []

        def _finish(fixed: dict[str, str], reason: str, *,
                    fallback: bool = False) -> dict[str, str]:
            for name in fixed:
                rejected.pop(name, None)
            merged = dict(files)
            merged.update(fixed)
            if fixed:
                self._log_event(
                    f"  Repair updated {len(fixed)} file(s): "
                    f"{', '.join(sorted(fixed))}"
                )
            else:
                self._log_event(
                    "  WARNING: Edit repair produced no usable change"
                )
            for name, why in sorted(rejected.items()):
                self._log_event(f"  Repair rejected {name}: {why}")
            self._note_rejections(rejected)
            extra: dict[str, Any] = {
                "usage": usage,
                "protocol": "block_edit",
                "edits_requested": edits_requested,
                "edits_applied": applied_total,
                "anchor_fallbacks": anchor_fallbacks,
                "bytes_before": sum(
                    len(files[n]) for n in shown if n in files
                ),
                "bytes_after": sum(
                    len(merged.get(n, "")) for n in shown if n in files
                ),
                "changed_lines": {
                    n: _count_changed_lines(files.get(n, ""), merged.get(n, ""))
                    for n in sorted(fixed)
                },
                "anchor_missing": sorted(
                    n for n, why in rejected.items()
                    if why.startswith(("anchor_missing", "multiple_matches"))
                ),
                "anchor_events": list(anchor_events),
                "response_excerpt": excerpt_text,
                "fallback_whole_file": fallback,
            }
            if rejected:
                extra["rejected_reasons"] = dict(rejected)
            if protocol_err:
                extra["protocol_error"] = protocol_err
            _record_repair_trace(
                self._stage_dir,
                phase="agent_repair",
                attempt=attempt,
                max_attempts=max_attempts,
                prompt=base_prompt,
                response=excerpt_text,
                model=str(getattr(resp, "model", "") or ""),
                truncated=None,
                accepted=sorted(fixed),
                rejected=sorted(set(shown) - set(fixed)),
                reason=reason,
                extra=extra,
            )
            return merged

        if len(base_prompt) > self._prompt_budget_chars():
            self._log_event(
                "  Edit prompt over hard cap — falling back to per-file repair"
            )
            fixed, why = self._repair_files_individually(
                files, allowed, issues_text, contract_ctx, blueprint,
            )
            rejected.update(why)
            return _finish(fixed, "prompt_too_large")

        for round_no in range(2):
            prompt = base_prompt
            if round_no:
                prompt += self._anchor_retry_block(files, shown)
            resp = self._chat(system, prompt, max_tokens=8192)
            usage = {
                "prompt_tokens": int(getattr(resp, "prompt_tokens", 0) or 0),
                "completion_tokens": int(
                    getattr(resp, "completion_tokens", 0) or 0
                ),
                "total_tokens": int(getattr(resp, "total_tokens", 0) or 0),
                "finish_reason": str(
                    getattr(resp, "finish_reason", "") or ""
                ),
            }
            excerpt_text = patch_edit.excerpt(resp.content)
            if getattr(resp, "truncated", False) or (
                getattr(resp, "finish_reason", "") == "length"
            ):
                # P-236 (D-6): an edit reply is small; truncation means the
                # model ignored the protocol.  Do not continue a rewrite.
                rejected.update({
                    name: "truncated_after_escalation" for name in allowed
                })
                break
            if (
                str(resp.content).strip().strip("`").strip().upper()
                == "NO_CHANGE"
            ):
                rejected.update({name: "no_change" for name in allowed})
                break
            clean, preamble = patch_edit.strip_reply_protocol(resp.content)
            _kind, err, meta = patch_edit.classify_reply(resp.content)
            meta["preamble_stripped"] = bool(
                preamble or meta.get("preamble_stripped")
            )
            if err:
                protocol_err = err
                rejected.update({name: err for name in allowed})
                break
            if meta.get("preamble_stripped"):
                self._log_event(
                    "  Stripped prose/fence preamble from repair reply"
                )
            has_edits = patch_edit.has_edit_markers(clean)
            if not has_edits:
                candidates = self._extract_files(clean)
                if set(candidates) == {"main.py"}:
                    # The extractor renames a single block to main.py; recover
                    # the real name from the ``filename:`` marker.
                    recovered = {}
                    for name in sorted(allowed):
                        block = _extract_named_block(clean, name)
                        if block is not None:
                            recovered[name] = block
                    if recovered:
                        candidates = recovered
                for name in list(candidates):
                    if name in large:
                        # D-8: a large file answered whole is a protocol
                        # violation, not a fix.
                        protocol_err = (
                            "protocol_violation: whole file returned for a "
                            "large file"
                        )
                        rejected[name] = protocol_err
                        candidates.pop(name)
                accepted_now, why = self._accept_repair_files(
                    files, candidates, blueprint, allowed=allowed,
                )
                rejected.update(why)
                accepted.update(accepted_now)
                if not candidates:
                    rejected.update({
                        name: "protocol_violation: no edit block"
                        for name in allowed if name not in accepted
                    })
                break
            try:
                specs = patch_edit.parse_edit_reply(clean)
            except patch_edit.PatchError as exc:
                protocol_err = f"protocol_violation: {exc.detail}"
                rejected.update({
                    name: protocol_err
                    for name in allowed if name not in accepted
                })
                break
            edits_requested += len(specs)
            by_file: dict[str, list[patch_edit.EditSpec]] = {}
            for spec in specs:
                target = spec.file.replace("\\", "/").split("/")[-1]
                by_file.setdefault(target, []).append(spec)
            for name, group in sorted(by_file.items()):
                if name not in files:
                    rejected[name] = "unknown_file"
                    continue
                if name not in allowed:
                    # D-8: run T rewrote data.py while only models/main were
                    # affected; an out-of-scope edit is never applied.
                    rejected[name] = "unaffected_file: not in affected set"
                    continue
                try:
                    result = patch_edit.apply_edits(
                        files[name], group, file_name=name,
                    )
                except patch_edit.PatchError as exc:
                    why = exc.code + (
                        f": {exc.detail}" if exc.detail else ""
                    )
                    rejected[name] = why
                    if exc.code in ("anchor_missing", "multiple_matches"):
                        anchor_failed = True
                        anchor_events.append({
                            "round": round_no, "file": name, "reason": why,
                        })
                    continue
                accepted_now, why = self._accept_repair_files(
                    files, {name: result.text}, blueprint, allowed={name},
                )
                rejected.update(why)
                if name in accepted_now:
                    accepted[name] = accepted_now[name]
                    applied_total += result.applied
                    levels.extend(result.levels)
            if accepted:
                break
            if not anchor_failed:
                break
            # D-4: re-anchor against the current file and try once more.
            anchor_fallbacks += 1
            self._log_event(
                "  Edit anchor did not match — retrying with the current "
                "definition index"
            )

        if accepted:
            return _finish(accepted, "block_edit")
        # D-6: after two failed anchors, allow one whole-file request per file.
        self._log_event(
            "  Edit protocol produced no usable edit — falling back to one "
            "whole-file request per file"
        )
        fixed, why = self._repair_files_individually(
            files, allowed, issues_text, contract_ctx, blueprint,
        )
        rejected.update(why)
        return _finish(
            fixed,
            "fallback_whole_file" if fixed else "rejected_all",
            fallback=True,
        )

    @staticmethod
    def _anchor_retry_block(files: dict[str, str], names: list[str]) -> str:
        """P-236 (D-4): show definition line ranges for a failed anchor."""
        lines = [
            "\n## Anchor retry", "",
            "The previous OLD block did not match the current file. Re-read it "
            "above and copy OLD verbatim (including indentation).",
        ]
        for name in names:
            spans = _top_level_spans(files.get(name, ""))
            if not spans:
                continue
            lines.append(f"\n### {name} — exact definition ranges")
            for symbol, start, end in spans[:60]:
                lines.append(f"- {symbol}: lines {start}-{end}")
        return "\n".join(lines) + "\n"

    def _repair_files_individually(
        self,
        files: dict[str, str],
        affected: set[str],
        issues_text: str,
        contract_ctx: str,
        blueprint: dict[str, Any] | None,
    ) -> tuple[dict[str, str], dict[str, str]]:
        """P-231 (D-6): repair one file per request after a split truncation.

        The combined prompt asks for every affected file, so its output grows
        with the number of files and truncates at 32 768 (run O: five files,
        four rounds).  One request per file keeps every reply small enough to
        arrive complete.
        """
        fixed: dict[str, str] = {}
        rejected: dict[str, str] = {}
        system = self._pm.system("code_generation")
        for name in sorted(n for n in affected if n in files):
            prompt = (
                f"The file `{name}` has CRITICAL issues.\n\n"
                "## Critical Issues\n"
                f"{issues_text}\n\n"
                "## Architecture Blueprint — symbol contract\n"
                f"{contract_ctx}\n\n"
                f"## Current `{name}`\n"
                f"```filename:{name}\n{files[name]}\n```\n\n"
                "## Rules\n"
                "1. Fix every critical issue that applies to this file\n"
                "2. Preserve every declared class/function name; change nothing "
                "else\n"
                f"3. Output ONLY `{name}` as one ```filename:{name}``` block\n"
            )
            resp = self._chat(system, prompt, max_tokens=16384)
            truncated = bool(getattr(resp, "truncated", False)) or (
                getattr(resp, "finish_reason", "") == "length"
            )
            if truncated:
                # P-235 (C-4): continue the partial reply rather than resend.
                _partial = str(getattr(resp, "content", "") or "")
                _cont = self._chat_continued(
                    system, prompt, _partial, max_tokens=32768,
                )
                resp, truncated = _splice_continuation(_partial, _cont)
            if truncated:
                rejected[name] = "truncated_after_escalation"
                continue
            candidates = self._extract_files(resp.content)
            if name not in candidates:
                # P-231: a bare block without a filename marker is recovered
                # for the file we asked about instead of being dropped.
                rescued = _extract_named_block(resp.content, name)
                if rescued is not None:
                    candidates = {name: rescued}
            accepted, why = self._accept_repair_files(
                files, candidates, blueprint, allowed={name},
            )
            if accepted:
                fixed.update(accepted)
            if why:
                rejected.update(why)
            if name not in fixed and name not in rejected:
                # P-233: an accepted file must never be recorded as rejected.
                # The P-231 version marked every accepted file "not_returned",
                # so P-226 stopped a repair round that had fixed all five
                # files (run Q, 16:26:15Z).
                rejected[name] = "not_returned"
        return fixed, rejected

    def _accept_repair_files(
        self,
        files: dict[str, str],
        candidates: dict[str, str],
        blueprint: dict[str, Any] | None,
        *,
        allowed: set[str] | None = None,
    ) -> tuple[dict[str, str], dict[str, str]]:
        """Keep only repair files that cannot make the project worse (P-222).

        A repair reply may fix issues; it may not introduce syntax errors,
        break the entrypoint contract, add unknown modules, or drop
        blueprint-declared symbols.  In run K four consecutive repairs
        replaced a valid ``data.py`` with fragments until seven declared
        symbols were gone, and only the stage-exit gate noticed 59 minutes
        later.  Rejecting the file keeps the last known-good version, so the
        next validation round reports the original issue instead of a new
        one.

        P-236 (D-8): ``allowed`` is the affected set.  A file outside it is
        ``unaffected_file`` even if the model returned it unchanged; run T
        merged data.py while only models/main were affected.  A byte-identical
        candidate is ``no_change`` so it cannot count as a repair.
        """
        accepted: dict[str, str] = {}
        rejected: dict[str, str] = {}
        for name, code in candidates.items():
            if name not in files and name != "main.py":
                rejected[name] = "unknown_file"
                continue
            if allowed is not None and name not in allowed and not (
                name == "main.py" and name not in files
            ):
                # D-8 rejects out-of-scope *existing* files; creating the
                # missing entrypoint is a real fix, not scope creep.
                rejected[name] = "unaffected_file: not in affected set"
                continue
            before_code = files.get(name, "")
            if before_code.strip() and before_code.strip() == str(code).strip():
                rejected[name] = "no_change"
                continue
            if name.endswith(".py"):
                try:
                    ast.parse(code)
                except SyntaxError as exc:
                    rejected[name] = (
                        f"syntax_error: {exc.msg} (line {exc.lineno})"
                    )
                    continue
                # P-387 (S-5-c): ast.parse accepts a misplaced future import
                # that compile() rejects; repair replies must satisfy both.
                compile_err = _syntax_error(code, name)
                if compile_err is not None:
                    rejected[name] = (
                        f"syntax_error: {compile_err.msg} "
                        f"(line {compile_err.lineno})"
                    )
                    continue
            if name == "main.py":
                issues = entrypoint_issues(
                    code, metric=getattr(self, "_metric", "") or None,
                )
                if issues:
                    rejected[name] = (
                        "entrypoint_contract: " + "; ".join(issues)
                    )
                    continue
            # P-231 (D-7): a repair that keeps less than half of the file's
            # non-blank lines is a rewrite, not a fix.  Run K replaced a
            # 9-symbol data.py with a 2-symbol fragment this way.  Checked
            # after the symbol gate so the reason names the precise loss.
            if blueprint is not None:
                before = missing_symbols(blueprint, name, files.get(name, ""))
                after = missing_symbols(blueprint, name, code)
                if len(after) > len(before):
                    lost = sorted(set(after) - set(before))
                    rejected[name] = (
                        "symbol_contract: loses " + ", ".join(lost[:6])
                    )
                    continue
            before_lines = [l for l in before_code.splitlines() if l.strip()]
            after_lines = [l for l in code.splitlines() if l.strip()]
            if before_lines and len(after_lines) * 2 < len(before_lines):
                rejected[name] = (
                    f"catastrophic_rewrite: kept {len(after_lines)}/"
                    f"{len(before_lines)} non-blank lines"
                )
                continue
            # P-235 (C-3): line count alone misses a hollowed file whose
            # remaining code is verbose.  A module that had several top-level
            # definitions must keep at least 80% of them (run S shipped
            # monitors.py as 2.8 KB with 0 of 5 classes).
            before_top = _top_level_names(before_code)
            after_top = _top_level_names(code)
            if len(before_top) >= 3 and len(after_top) * 5 < len(before_top) * 4:
                rejected[name] = (
                    f"definition_coverage: kept {len(after_top)}/"
                    f"{len(before_top)} top-level definitions"
                )
                continue
            accepted[name] = code
        return accepted, rejected

    # ── Phase 2b: Single-Shot Generate + Exec-Fix (legacy) ───────────────

    def _phase2_generate_and_fix(
        self,
        topic: str,
        exp_plan: str,
        metric: str,
        pkg_hint: str,
        arch_spec: str,
        max_tokens: int,
    ) -> dict[str, str]:
        """Generate code in single shot, then iteratively fix via sandbox."""
        self._log_event("Phase 2: Single-shot generate + exec-fix")

        # Initial generation (uses the existing code_generation prompt)
        files = self._generate_code(
            topic, exp_plan, metric, pkg_hint, arch_spec, max_tokens,
        )
        if not files:
            self._log_event("  WARNING: empty generation, returning fallback")
            return files

        return self._exec_fix_loop(files)

    def _exec_fix_ok_or_legacy(self) -> bool:
        """Latest sandbox outcome; no sandbox run keeps the legacy success."""
        info = getattr(self, "_last_exec_fix", None)
        if not isinstance(info, dict) or not info.get("ran"):
            return True
        return bool(info.get("ok"))

    def _exec_fix_loop(
        self, files: dict[str, str], *, phase: str | None = None,
    ) -> dict[str, str]:
        """Run exec-fix loop if sandbox is available."""
        phase_name = str(
            phase or getattr(self, "_exec_fix_phase", "initial") or "initial"
        )
        if not self._sandbox_factory or self._cfg.exec_fix_max_iterations <= 0:
            self._last_exec_fix = {
                "ran": False,
                "ok": True,
                "returncode": None,
                "iterations": 0,
                "phase": phase_name,
                "snapshot": self._last_exec_fix.get("snapshot"),
                "digest": self._last_exec_fix.get("digest", ""),
            }
            return files

        ran = False
        ok = False
        returncode: int | None = None
        iterations = 0
        for i in range(self._cfg.exec_fix_max_iterations):
            iterations = i + 1
            result = self._run_in_sandbox(files)
            returncode = getattr(result, "returncode", 1)
            ran = True
            if returncode == 0:
                ok = True
                self._log_event(f"  Exec-fix iter {i}: code runs OK")
                snapshot = dict(files)
                self._last_exec_fix = {
                    "ran": True,
                    "ok": True,
                    "returncode": returncode,
                    "iterations": iterations,
                    "phase": phase_name,
                    "snapshot": snapshot,
                    "digest": _files_digest(snapshot),
                }
                break

            self._log_event(
                f"  Exec-fix iter {i}: crashed (rc={returncode}), "
                f"stderr={len(result.stderr or '')} chars"
            )
            files = self._fix_runtime_error(files, result)

        if not ok:
            self._last_exec_fix = {
                "ran": ran,
                "ok": False if ran else True,
                "returncode": returncode,
                "iterations": iterations,
                "phase": phase_name,
                "snapshot": self._last_exec_fix.get("snapshot"),
                "digest": self._last_exec_fix.get("digest", ""),
            }
        return files

    def _generate_code(
        self,
        topic: str,
        exp_plan: str,
        metric: str,
        pkg_hint: str,
        arch_spec: str,
        max_tokens: int,
    ) -> dict[str, str]:
        """Single code generation call with architecture spec injected."""
        # Inject architecture specification into the pkg_hint slot
        hint = pkg_hint
        if arch_spec:
            hint = (
                f"{pkg_hint}\n\n"
                "## ARCHITECTURE SPECIFICATION (follow this file and class structure)\n"
                f"{arch_spec}\n"
            )

        # BUG-004: Inject numerical stability requirements
        hint += (
            "\n\n## NUMERICAL STABILITY (MANDATORY)\n"
            "- Add gradient clipping: `torch.nn.utils.clip_grad_norm_(params, 1.0)`\n"
            "- After each optimizer step, check for NaN loss:\n"
            "  `if torch.isnan(loss): print('FAIL: NaN detected'); break`\n"
            "- When logging metrics, guard against NaN/Inf:\n"
            "  `v = float(val); v = 0.0 if (math.isnan(v) or math.isinf(v)) else v`\n"
            "- For RL: clip rewards to [-10, 10], use reward normalization\n"
        )

        sp = self._pm.for_stage(
            "code_generation",
            topic=topic,
            metric=metric,
            pkg_hint=hint,
            exp_plan=exp_plan,
        )
        resp = self._chat(sp.system, sp.user, max_tokens=max_tokens)

        files = self._extract_files(resp.content)
        truncated = bool(getattr(resp, "truncated", False))
        if not files and (resp.content.strip() or truncated):
            # Retry with higher token budget (P-178: also on truncation)
            self._log_event(
                "  Empty extraction%s, retrying with 32768 tokens"
                % (" after truncation" if truncated else "")
            )
            resp = self._chat(sp.system, sp.user, max_tokens=32768)
            files = self._extract_files(resp.content)

        return files

    def _fix_runtime_error(
        self, files: dict[str, str], result: Any,
    ) -> dict[str, str]:
        """Fix a runtime error using targeted or full-file repair.

        E-05: Parse the error traceback to identify the failing file and
        line, then send only the affected file with a focused context
        window.  Falls back to full-file repair if parsing fails.
        """
        stderr_tail = (result.stderr or "")[-3000:]
        stdout_tail = "\n".join(
            (result.stdout or "").split("\n")[-50:]
        )

        # Try targeted repair first (E-05)
        error_loc = self._parse_error_location(stderr_tail, files)
        if error_loc:
            fname, lineno, error_msg = error_loc
            self._log_event(
                f"  Targeted repair: {fname}:{lineno} — {error_msg[:80]}"
            )
            fixed = self._targeted_file_repair(
                files, fname, lineno, error_msg, stderr_tail,
            )
            if fixed:
                return fixed

        # Fallback: full-file repair
        files_ctx = self._format_files(files)
        sp = self._pm.sub_prompt(
            "code_exec_fix",
            stderr=stderr_tail or "(empty)",
            stdout_tail=stdout_tail or "(empty)",
            returncode=str(result.returncode),
            files_context=files_ctx,
        )
        resp = self._chat(sp.system, sp.user, max_tokens=16384)

        fixed = self._extract_files(resp.content)
        if fixed:
            # P-342: the p340 run lost a valid main.py exactly here.
            return self._merge_late_write(files, fixed, phase="exec_fix")
        return files

    @staticmethod
    def _parse_error_location(
        stderr: str, files: dict[str, str],
    ) -> tuple[str, int, str] | None:
        """Parse Python traceback to find failing file and line.

        Returns (filename, line_number, error_message) or None.
        """
        known_files = set(files.keys())
        # Parse traceback lines: File "xxx.py", line NNN
        tb_pattern = re.compile(
            r'File "(?:[^"]*[/\\])?([^"]+\.py)", line (\d+)'
        )
        matches = list(tb_pattern.finditer(stderr))
        if not matches:
            return None

        # Find the last match that references one of our files
        for m in reversed(matches):
            fname = m.group(1)
            lineno = int(m.group(2))
            if fname in known_files:
                # Extract error message (last line of stderr)
                lines = stderr.strip().split("\n")
                error_msg = lines[-1] if lines else "Unknown error"
                return fname, lineno, error_msg

        return None

    def _targeted_file_repair(
        self,
        files: dict[str, str],
        target_file: str,
        error_line: int,
        error_msg: str,
        full_stderr: str,
    ) -> dict[str, str] | None:
        """Repair a single file with focused context around the error."""
        if target_file not in files:
            return None

        code = files[target_file]
        code_lines = code.split("\n")
        total_lines = len(code_lines)

        # Extract context window: ±30 lines around error
        window = 30
        start = max(0, error_line - window - 1)
        end = min(total_lines, error_line + window)
        context_lines = code_lines[start:end]

        # Number the lines for the LLM
        numbered = "\n".join(
            f"{start + i + 1:4d} | {line}"
            for i, line in enumerate(context_lines)
        )

        # Build compact dependency context (summaries only)
        dep_summaries = ""
        for fname, fcode in files.items():
            if fname != target_file and fname.endswith(".py"):
                summary = self._build_code_summary(fname, fcode)
                dep_summaries += (
                    f"\n### {fname}: "
                    f"{len(summary.get('classes', []))} classes, "
                    f"{len(summary.get('functions', []))} functions\n"
                )
                for cls in summary.get("classes", []):
                    methods = ", ".join(
                        m["name"] for m in cls.get("methods", [])
                    )
                    dep_summaries += (
                        f"  class {cls['name']}"
                        f"({', '.join(cls.get('bases', []))})"
                        f": [{methods}]\n"
                    )

        prompt = (
            f"Fix the runtime error in `{target_file}` at line {error_line}.\n\n"
            f"## Error\n```\n{error_msg}\n```\n\n"
            f"## Full Traceback (last 1500 chars)\n"
            f"```\n{full_stderr[-1500:]}\n```\n\n"
            f"## {target_file} (lines {start + 1}-{end})\n"
            f"```python\n{numbered}\n```\n\n"
            f"## Other Files in Project\n{dep_summaries}\n\n"
            f"## Full File ({target_file}, {total_lines} lines)\n"
            f"```python\n{code}\n```\n\n"
            f"Output the COMPLETE fixed `{target_file}` in "
            f"```filename:{target_file}``` format. Fix the root cause, "
            f"not just the symptom."
        )

        sys_prompt = (
            "You are a debugging expert. Fix the specific runtime error "
            "shown. Preserve experiment design and scientific methodology. "
            "Output the COMPLETE fixed file."
        )
        resp = self._chat(sys_prompt, prompt, max_tokens=16384)

        fixed = self._extract_files(resp.content)
        if not fixed:
            # Try extracting as single file
            code_match = re.search(
                r"```(?:python|filename:\S+)\s*\n(.*?)```",
                resp.content, re.DOTALL,
            )
            if code_match:
                fixed = {target_file: code_match.group(1).strip()}

        if fixed and target_file in fixed:
            self._log_event(
                f"  Targeted repair applied to {target_file} "
                f"({len(fixed[target_file].split(chr(10)))} lines)"
            )
            # P-342: models often echo other files; each is guarded on merge.
            return self._merge_late_write(
                files, fixed, phase="targeted_repair",
            )

        return None

    # ── Phase 3: Solution Tree Search ─────────────────────────────────────

    def _phase3_tree_search(
        self,
        topic: str,
        exp_plan: str,
        metric: str,
        pkg_hint: str,
        arch_spec: str,
        max_tokens: int,
    ) -> tuple[SolutionNode, int]:
        """Explore multiple candidate solutions via tree search."""
        self._log_event("Phase 3: Solution tree search")
        all_nodes: list[SolutionNode] = []

        # Generate initial candidates
        n_cand = max(self._cfg.tree_search_candidates, 1)
        for k in range(n_cand):
            self._log_event(f"  Generating candidate {k + 1}/{n_cand}")
            files = self._generate_code(
                topic, exp_plan, metric, pkg_hint, arch_spec, max_tokens,
            )
            node = SolutionNode(
                node_id=f"gen-{k}",
                files=files,
                depth=0,
                generation_method="initial",
            )
            all_nodes.append(node)

        # Iterative evaluate-fix-branch loop
        for depth in range(self._cfg.tree_search_max_depth):
            # Evaluate unevaluated nodes
            for node in all_nodes:
                if not node.evaluated:
                    self._evaluate_node(node, metric)

            # Sort by score
            all_nodes.sort(key=lambda n: n.score, reverse=True)

            self._log_event(
                f"  Depth {depth}: {len(all_nodes)} nodes, "
                f"best={all_nodes[0].node_id} score={all_nodes[0].score:.2f}"
            )

            # If best runs OK, we're done
            if all_nodes[0].runs_ok:
                break

            # Generate fix variants for top-2 crashing candidates
            new_nodes: list[SolutionNode] = []
            for node in all_nodes[:2]:
                if not node.runs_ok:
                    fixed_files = self._fix_runtime_error(
                        node.files,
                        _SimpleResult(
                            returncode=node.returncode,
                            stdout=node.stdout,
                            stderr=node.stderr,
                        ),
                    )
                    new_node = SolutionNode(
                        node_id=f"{node.node_id}-fix{depth}",
                        files=fixed_files,
                        parent_id=node.node_id,
                        depth=depth + 1,
                        generation_method="fix",
                    )
                    new_nodes.append(new_node)

            all_nodes.extend(new_nodes)

        # Final evaluation of any remaining unevaluated nodes
        for node in all_nodes:
            if node.returncode == -1:
                self._evaluate_node(node, metric)

        all_nodes.sort(key=lambda n: n.score, reverse=True)
        best = all_nodes[0]
        self._log_event(
            f"  Tree search complete: best={best.node_id} "
            f"score={best.score:.2f}, explored {len(all_nodes)} nodes"
        )

        return best, len(all_nodes)

    def _evaluate_node(self, node: SolutionNode, metric_key: str) -> None:
        """Run a node's code in sandbox and update its score."""
        if not node.files:
            node.score = 0.0
            return

        result = self._run_in_sandbox(
            node.files,
            timeout_sec=self._cfg.tree_search_eval_timeout_sec,
        )
        node.evaluated = True
        node.returncode = result.returncode
        node.stdout = result.stdout
        node.stderr = result.stderr
        node.runs_ok = result.returncode == 0
        node.metrics = dict(result.metrics) if result.metrics else {}
        node.score = self._score_node(node, metric_key)

    @staticmethod
    def _score_node(node: SolutionNode, metric_key: str) -> float:
        """Score a solution node based on execution results."""
        score = 0.0
        if node.runs_ok:
            score += 1.0
        if node.stdout and len(node.stdout) > 100:
            score += 0.3  # produces meaningful output
        if node.metrics:
            score += 0.5
            if metric_key in node.metrics:
                score += 0.5
        if node.stderr and "Error" in node.stderr:
            score -= 0.2
        return max(score, 0.0)

    # ── Phase 5: Multi-Agent Review Dialog ────────────────────────────────

    def _phase4_review(
        self,
        files: dict[str, str],
        topic: str,
        exp_plan: str,
        metric: str,
    ) -> tuple[dict[str, str], int]:
        """Reviewer agent examines code; coder fixes critical issues."""
        self._log_event("Phase 4: Review dialog")

        rounds = 0
        for r in range(self._cfg.review_max_rounds):
            rounds += 1
            files_ctx = self._format_files(files)

            sp = self._pm.sub_prompt(
                "code_reviewer",
                topic=topic,
                exp_plan=exp_plan,
                metric=metric,
                files_context=files_ctx,
            )
            resp = self._chat(sp.system, sp.user, max_tokens=4096)

            review = self._parse_json(resp.content)
            if not isinstance(review, dict) or not review:
                self._log_event(
                    f"  Review round {r + 1}: could not parse JSON, skipping"
                )
                break

            verdict = review.get("verdict", "APPROVE")
            score = review.get("score", 10)
            critical = review.get("critical_issues", [])

            self._log_event(
                f"  Review round {r + 1}: verdict={verdict}, score={score}, "
                f"critical_issues={len(critical)}"
            )

            if verdict == "APPROVE" or not critical:
                break

            # Fix critical issues using the code_generation system prompt
            fix_prompt = (
                "A code reviewer found these critical issues in your experiment code.\n"
                "Fix ALL of them while preserving the experiment design.\n\n"
                "## Critical Issues\n"
                + "\n".join(f"- {issue}" for issue in critical)
                + f"\n\n## Current Code\n{files_ctx}\n\n"
                "Output ALL files in ```filename:xxx.py``` format, "
                "including unchanged files."
            )
            sys_prompt = self._pm.system("code_generation")
            fix_resp = self._chat(sys_prompt, fix_prompt, max_tokens=16384)

            fixed = self._extract_files(fix_resp.content)
            if fixed:
                before_files = files
                files = {**files, **fixed}
                files = self._guard_rewrites(before_files, files)
                files = self._merge_late_write(
                    before_files, files, phase="review",
                )
                files = self._protect_entrypoint(before_files, files)

        return files, rounds

    # ── Helpers ────────────────────────────────────────────────────────────

    def _model_limits(self) -> ModelLimits:
        """Endpoint limits (P-240 W-1); fake/unknown clients stay conservative."""
        try:
            limits = getattr(self._llm, "limits", None)
        except Exception:  # noqa: BLE001 - capability lookup must not fail codegen
            return UNKNOWN_LIMITS
        return limits if isinstance(limits, ModelLimits) else UNKNOWN_LIMITS

    def _prompt_budget_chars(self) -> int:
        """Hard character cap for one prompt (W-3): token budget, else legacy 140k."""
        return prompt_budget_chars(self._model_limits())

    def _files_budget_chars(self) -> int:
        """Share of the prompt budget reserved for file contents (DESIGN: 40%)."""
        return max(60_000, int(self._prompt_budget_chars() * 0.4))

    def _chat_with_ladder(
        self,
        system: str,
        user: str,
        *,
        start: int = DEFAULT_OUTPUT_TOKENS,
        extra_body: dict[str, Any] | None = None,
        label: str = "response",
        role: str = "generic",
    ) -> tuple[Any, int]:
        """Escalate the output budget only while the reply is truncated (W-2).

        Rungs come from the endpoint registry: an unknown endpoint keeps the
        pre-P-240 ``start → 32,768`` ladder, while a model advertising 65,536
        adds the third rung.  Non-``length`` failures never escalate.

        P-388 S-3: records one ``ladder_history`` entry per call and raises
        the per-role sticky floor after a truncation so later calls of the
        same role do not probe from the low rung again.
        """
        started = time.perf_counter()
        limits = self._model_limits()
        steps = output_ladder(limits, start=start)
        cap = max(
            int(steps[0]),
            int(getattr(limits, "max_output_tokens", 0) or 0),
        )
        resp: Any = None
        budget = steps[0]
        truncated_count = 0
        calls = 0
        for idx, budget in enumerate(steps):
            kwargs: dict[str, Any] = {"max_tokens": budget}
            if extra_body:
                kwargs["extra_body"] = extra_body
            calls += 1
            resp = self._chat(system, user, **kwargs)
            if not getattr(resp, "truncated", False):
                break
            truncated_count += 1
            if idx + 1 < len(steps):
                next_rung = steps[idx + 1]
                self._ladder_sticky[role] = max(
                    self._ladder_sticky.get(role, 0),
                    min(cap, next_rung),
                )
                self._log_event(
                    f"  {label} truncated (finish_reason=length) — "
                    f"retrying with {next_rung}"
                )
            else:
                self._ladder_sticky[role] = max(
                    self._ladder_sticky.get(role, 0),
                    min(cap, budget),
                )
        elapsed = round(time.perf_counter() - started, 3)
        self._codegen_diag.setdefault("ladder_history", []).append({
            "label": label,
            "role": role,
            "start": int(steps[0]),
            "rungs": [int(rung) for rung in steps],
            "budget": int(budget),
            "truncated_count": int(truncated_count),
            "calls": int(calls),
            "elapsed_sec": elapsed,
        })
        return resp, budget

    def _chat(
        self,
        system: str,
        user: str,
        max_tokens: int = 8192,
        extra_body: dict[str, Any] | None = None,
    ) -> Any:
        """Make an LLM call and track count."""
        self._calls += 1
        messages = [{"role": "user", "content": user}]
        kwargs: dict[str, Any] = {
            "messages": messages,
            "system": system,
            "max_tokens": max_tokens,
        }
        if extra_body:
            kwargs["extra_body"] = extra_body
        return self._llm.chat(**kwargs)

    def _chat_continued(
        self,
        system: str,
        user: str,
        partial: str,
        *,
        max_tokens: int = 32768,
    ) -> Any:
        """P-235 (C-4): ask for the remainder of a truncated reply."""
        self._calls += 1
        messages = [
            {"role": "user", "content": user},
            {"role": "assistant", "content": str(partial or "")},
            {
                "role": "user",
                "content": (
                    "Your previous response was cut off by the output limit. "
                    "Continue from exactly where it stopped and output ONLY "
                    "the remaining text. Do not repeat what you already wrote."
                ),
            },
        ]
        return self._llm.chat(
            messages=messages, system=system, max_tokens=max_tokens,
        )

    def _record_file_smoke_result(
        self, file_name: str, result: FileSmokeResult,
    ) -> None:
        """Append a smoke result to diagnostics and (on fail) failure JSONL.

        Only summary strings and timings are stored — never code body (I-2).
        """
        self._codegen_diag.setdefault("file_smoke", []).append({
            "file": file_name,
            "status": result.status,
            "detail": result.detail,
            "elapsed_sec": result.elapsed_sec,
        })
        if result.status != "fail":
            return
        try:
            directory = Path(self._stage_dir)
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / "module_failures.jsonl"
            with path.open("a", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(
                        {
                            "file": file_name,
                            "reason": "file_smoke_failed",
                            "detail": result.detail,
                            "elapsed_sec": result.elapsed_sec,
                            "failure_class": "file_smoke_failed",
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        except Exception as exc:  # noqa: BLE001 - best effort
            logger.warning(
                "could not record file smoke failure for %s: %s",
                file_name,
                exc,
            )

    @staticmethod
    def _smoke_detail(detail: str) -> str:
        return str(detail or "")[:200]

    def _file_smoke_check(
        self,
        file_name: str,
        code: str,
        *,
        generated_files: dict[str, str],
        blueprint: dict[str, Any],
    ) -> FileSmokeResult:
        """Import one module in a temp sandbox and check declared symbols.

        P-388 S-2: lightweight runtime gate after compile + contract checks.
        ``observe`` records only; ``enforce`` raises ``ModuleExtractionError``
        with reason ``file_smoke_failed`` on a real module failure.  Missing
        external libraries and unrunnable sandboxes degrade to ``deferred``.
        """
        started = time.perf_counter()
        gate = str(FILE_SMOKE_GATE or "observe").strip().lower()

        def _finish(status: str, detail: str = "") -> FileSmokeResult:
            result = FileSmokeResult(
                status=status,
                detail=self._smoke_detail(detail),
                elapsed_sec=round(time.perf_counter() - started, 3),
            )
            self._record_file_smoke_result(file_name, result)
            if status == "fail" and gate == "enforce":
                raise ModuleExtractionError(
                    file_name=file_name, reason="file_smoke_failed",
                )
            return result

        if gate == "off":
            return _finish("skipped")

        spec: dict[str, Any] = {}
        for candidate in blueprint.get("files", []) or []:
            if (
                isinstance(candidate, dict)
                and str(candidate.get("name") or "") == file_name
            ):
                spec = candidate
                break
        deps = [
            dep for dep in (spec.get("dependencies") or [])
            if isinstance(dep, str)
        ]
        if any(
            dep != file_name and dep not in generated_files for dep in deps
        ):
            return _finish("deferred", "dependency_not_generated")

        sandbox_root = Path(self._stage_dir) / "agent_sandbox"
        try:
            sandbox_root.mkdir(parents=True, exist_ok=True)
        except OSError:
            return _finish("deferred", "sandbox_unavailable")

        files_to_write: dict[str, str] = dict(generated_files)
        files_to_write[file_name] = code
        symbols = declared_symbols(blueprint, file_name)
        generated_roots = sorted({
            _module_import_name(name).split(".")[0]
            for name in (
                *files_to_write.keys(),
                *[
                    str(item.get("name") or "")
                    for item in (blueprint.get("files", []) or [])
                    if isinstance(item, dict)
                ],
            )
            if name
        })
        payload: dict[str, Any] = {}
        proc: Any = None
        try:
            with tempfile.TemporaryDirectory(
                dir=str(sandbox_root), prefix="smoke_",
            ) as tmp:
                tmp_path = Path(tmp)
                root_resolved = tmp_path.resolve()
                for fname, content in files_to_write.items():
                    fpath = (tmp_path / str(fname)).resolve()
                    if not fpath.is_relative_to(root_resolved):
                        continue
                    fpath.parent.mkdir(parents=True, exist_ok=True)
                    fpath.write_text(str(content), encoding="utf-8")
                result_path = tmp_path / ".smoke_result.json"
                proc = subprocess.run(
                    [
                        sys.executable,
                        "-c",
                        _FILE_SMOKE_SCRIPT,
                        _module_import_name(file_name),
                        json.dumps(symbols),
                        json.dumps(generated_roots),
                        str(result_path),
                    ],
                    cwd=str(tmp_path),
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=FILE_SMOKE_TIMEOUT_SEC,
                )
                try:
                    payload = json.loads(
                        result_path.read_text(encoding="utf-8"),
                    )
                except (OSError, json.JSONDecodeError):
                    payload = {}
        except subprocess.TimeoutExpired:
            return _finish("deferred", "timeout")
        except OSError:
            return _finish("deferred", "sandbox_unavailable")
        except Exception as exc:  # noqa: BLE001 - smoke must not crash generation
            return _finish("deferred", f"sandbox_unavailable: {exc}")
        status = str(payload.get("status") or "")
        detail = str(payload.get("detail") or "")
        if status == "ok":
            return _finish("pass")
        if status == "missing_external":
            return _finish("deferred", detail)
        if status in ("error", "missing_symbols", "missing_generated"):
            return _finish("fail", detail or status)
        fallback = (
            detail
            or str(getattr(proc, "stderr", "") or "")
            or str(getattr(proc, "stdout", "") or "")
        ).strip()
        return _finish(
            "fail",
            f"smoke_failed(rc={getattr(proc, 'returncode', -1)}): {fallback}",
        )

    def _get_or_create_sandbox(self) -> _SandboxLike:
        """Lazily create a single sandbox instance for all validation runs."""
        if self._sandbox is None:
            sandbox_dir = self._stage_dir / "agent_sandbox"
            sandbox_dir.mkdir(parents=True, exist_ok=True)
            self._sandbox = self._sandbox_factory(
                self._exp_config, sandbox_dir,
            )
        return self._sandbox

    def _run_in_sandbox(
        self,
        files: dict[str, str],
        timeout_sec: int | None = None,
    ) -> Any:
        """Write files to a temp directory and run in sandbox."""
        if not self._sandbox_factory:
            raise RuntimeError("No sandbox factory configured")

        self._runs += 1
        timeout = timeout_sec or self._cfg.exec_fix_timeout_sec

        # Write files to a numbered attempt directory
        run_dir = self._stage_dir / "agent_runs" / f"attempt_{self._runs:03d}"
        run_dir.mkdir(parents=True, exist_ok=True)
        for fname, code in files.items():
            fpath = (run_dir / fname).resolve()
            # BUG-CA-10: Prevent path traversal from LLM-generated filenames
            if not fpath.is_relative_to(run_dir.resolve()):
                self._log_event(f"  WARNING: Skipping path-traversal filename: {fname}")
                continue
            fpath.parent.mkdir(parents=True, exist_ok=True)
            fpath.write_text(code, encoding="utf-8")

        # Run using the sandbox
        sandbox = self._get_or_create_sandbox()
        try:
            result = sandbox.run_project(run_dir, timeout_sec=timeout)
        except Exception as exc:
            self._log_event(f"  Sandbox run failed: {exc}")
            result = _SimpleResult(
                returncode=1,
                stdout="",
                stderr=f"Sandbox exception: {exc}",
            )

        return result

    def _extract_files(self, content: str) -> dict[str, str]:
        """Extract multi-file code blocks from LLM output."""
        # Local import to avoid circular dependency with executor.py
        from researchclaw.pipeline.executor import _extract_multi_file_blocks

        return _extract_multi_file_blocks(content)

    @staticmethod
    def _middle_truncate(text: str, limit: int) -> str:
        """Keep head and tail, drop the middle with an explicit marker.

        Mirrors the Codex output-truncation policy: keeping only the head
        loses the very lines the critical issues point at.
        """
        if limit <= 0 or len(text) <= limit:
            return text
        head_budget = int(limit * 0.6)
        tail_budget = max(0, limit - head_budget)
        head = text[:head_budget]
        tail = text[-tail_budget:] if tail_budget else ""
        omitted = len(text) - len(head) - len(tail)
        omitted_lines = (
            text.count("\n") - head.count("\n") - tail.count("\n")
        )
        marker = (
            f"\n... [truncated: {omitted} chars / {omitted_lines} lines "
            f"omitted, original {len(text)} chars] ...\n"
        )
        return head + marker + tail

    @classmethod
    def _format_files(
        cls, files: dict[str, str], *,
        keep_full: set[str] | None = None,
        budget: int = 60000,
    ) -> str:
        """Render files for a repair prompt within a character budget.

        P-228 (G-1): over budget, files the repair does not touch are replaced
        by their CodeMem summary; touched files stay complete but are
        middle-truncated to a per-file share.  Run L's repair prompt reached
        66k chars with no cap at all.
        """
        total = sum(len(v) for v in files.values())
        if total <= budget:
            return "\n\n".join(
                f"```filename:{f}\n{files[f]}\n```" for f in sorted(files)
            )
        keep = set(keep_full or ())
        full_parts: dict[str, str] = {}
        summary_parts: dict[str, str] = {}
        for fname in sorted(files):
            code = files[fname]
            if fname in keep:
                full_parts[fname] = code
            else:
                summary_parts[fname] = json.dumps(
                    cls._build_code_summary(fname, code), ensure_ascii=False,
                )
        summary_len = sum(len(v) + 40 for v in summary_parts.values())
        remaining = max(2000, budget - summary_len)
        per_file = max(1500, remaining // max(1, len(full_parts)))
        parts: list[str] = []
        for fname, code in full_parts.items():
            parts.append(
                f"```filename:{fname}\n{cls._middle_truncate(code, per_file)}\n```"
            )
        for fname, summary in summary_parts.items():
            parts.append(
                f"```filename:{fname}\n"
                f"# [summary — this file is not modified by this repair]\n"
                f"{summary}\n```"
            )
        return "\n\n".join(parts)

    @staticmethod
    def _parse_json(text: str) -> dict[str, Any] | None:
        """Best-effort JSON extraction from LLM response.

        BUG-17: Always returns ``dict | None`` — never a bare string or list,
        which would cause ``.get()`` crashes in callers.
        """
        def _as_dict(val: Any) -> dict[str, Any] | None:
            return val if isinstance(val, dict) else None

        # Direct parse
        try:
            return _as_dict(json.loads(text))
        except (json.JSONDecodeError, ValueError):
            pass
        # ```json``` fenced block
        m = re.search(r"```json\s*\n(.*?)```", text, re.DOTALL)
        if m:
            try:
                return _as_dict(json.loads(m.group(1)))
            except (json.JSONDecodeError, ValueError):
                pass
        # First {...} object (supports up to 2 levels of nesting)
        m = re.search(
            r"\{[^{}]*(?:\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}[^{}]*)*\}",
            text, re.DOTALL,
        )
        if m:
            try:
                return _as_dict(json.loads(m.group(0)))
            except (json.JSONDecodeError, ValueError):
                pass
        return None

    def _log_event(self, msg: str) -> None:
        """Log to both Python logger and the internal validation log."""
        logger.info("[CodeAgent] %s", msg)
        self._log.append(msg)


# ---------------------------------------------------------------------------
# Lightweight result stand-in for error plumbing
# ---------------------------------------------------------------------------


@dataclass
class _SimpleResult:
    """Minimal sandbox result for internal error plumbing."""

    returncode: int = 1
    stdout: str = ""
    stderr: str = ""
    elapsed_sec: float = 0.0
    metrics: dict[str, object] = field(default_factory=dict)
    timed_out: bool = False
