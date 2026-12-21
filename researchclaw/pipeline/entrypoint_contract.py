"""Stage 10 entrypoint contract (B-29).

``main.py`` is the only file Stage 12 executes.  A module can be valid Python
and still be useless as an entrypoint: without an ``if __name__ == "__main__"``
guard nothing runs, and without a ``METRIC_DEF`` line Stage 12 collects zero
metrics.  ``ast.parse`` accepts both cases, so the contract must be checked
explicitly.

Both ``code_agent`` (sequential generation) and ``_code_generation`` (repair
paths) use these helpers; keeping them in a neutral module avoids a circular
import between the two.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from typing import Mapping

from researchclaw.pipeline.metric_contract import normalize_metric
from researchclaw.pipeline.metric_scan import scan_source as _scan_metric_source

ENTRYPOINT_METRIC_VALUE_MISSING = "entrypoint_metric_value_missing"
ENTRYPOINT_METRICS_JSON_MISSING = "entrypoint_metrics_json_missing"

# A main.py rarely needs more than a few thousand tokens; 32768 leaves room
# for models that emit long preamble before the code block.
ENTRYPOINT_MAX_TOKENS = 32768
# B-30: some models re-implement every module inside main.py and blow past
# 32768 tokens twice.  Escalate once instead of retrying at the same budget.
ENTRYPOINT_RETRY_MAX_TOKENS = 65536
MAX_ENTRYPOINT_LINES = 150

_ENTRY_CALLABLES = (
    "main",
    "run",
    "run_experiment",
    "train",
    "train_model",
    "fit_model",
    "evaluate_model",
    "evaluate",
    "experiment",
    "execute",
)


def _zero_arg_callable(node: ast.AST) -> bool:
    """True when every required parameter has a default (callable as ``fn()``).

    P-342: widening ``_ENTRY_CALLABLES`` must not make the template call
    ``train_model(config, dataset)`` with no arguments.  Only functions that
    can run without inputs are eligible; signatures are never guessed.
    """
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    args = node.args
    positional = [*args.posonlyargs, *args.args]
    required = len(positional) - len(args.defaults)
    if required > 0:
        return False
    return all(default is not None for default in args.kw_defaults)


def _has_main_guard(tree: ast.AST) -> bool:
    """True when the module already has an ``if __name__ == "__main__"``."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue
        test = node.test
        if (
            isinstance(test, ast.Compare)
            and isinstance(test.left, ast.Name)
            and test.left.id == "__name__"
            and len(test.comparators) == 1
            and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value == "__main__"
        ):
            return True
    return False


def _required_args(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Positional parameters that have no default (call with zero args)."""
    args = node.args
    positional = list(args.posonlyargs) + list(args.args)
    return max(0, len(positional) - len(args.defaults))


def _entry_callable(tree: ast.AST) -> str | None:
    """Module-level entry callable that can be invoked with no arguments."""
    defined = {
        node.name: node
        for node in getattr(tree, "body", [])
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    for name in _ENTRY_CALLABLES:
        node = defined.get(name)
        if node is not None and _required_args(node) == 0:
            return name
    return None


@dataclass(frozen=True)
class EntrypointIssue:
    """One entrypoint contract gap with a stable code."""

    code: str
    detail: str


def _string_constants(tree: ast.AST) -> dict[str, str]:
    """Simple module/local string assignments that resolve f-string names."""
    constants: dict[str, str] = {}
    ambiguous: set[str] = set()
    for node in ast.walk(tree):
        targets: list[ast.Name] = []
        value: ast.AST | None = None
        if isinstance(node, ast.Assign):
            targets = [t for t in node.targets if isinstance(t, ast.Name)]
            value = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            targets = [node.target]
            value = node.value
        if not targets or not isinstance(value, ast.Constant):
            continue
        if not isinstance(value.value, str):
            continue
        for target in targets:
            previous = constants.get(target.id)
            if previous is not None and previous != value.value:
                ambiguous.add(target.id)
            else:
                constants[target.id] = value.value
    for name in ambiguous:
        constants.pop(name, None)
    return constants


_FORMAT_FIELD_RE = re.compile(r"\{\{|\}\}|\{([^{}]*)\}")


def _format_call_text(
    node: ast.Call, constants: dict[str, str],
) -> str | None:
    """Render ``template.format(...)`` with static argument literals.

    P-402 review: ``"{}: {}".format(name, value)`` carries the metric name in
    a positional argument, so concatenating receiver + args loses the
    ``<metric>:`` adjacency.  Substituting each format field with its
    argument's literal text keeps that adjacency when the name is static.
    Returns ``None`` when the receiver has no static template.
    """
    if not isinstance(node.func, ast.Attribute) or node.func.attr != "format":
        return None
    template = "".join(_expr_literals(node.func.value, constants))
    if not template:
        return None
    positional = ["".join(_expr_literals(arg, constants)) for arg in node.args]
    keywords = {
        kw.arg: "".join(_expr_literals(kw.value, constants))
        for kw in node.keywords
        if kw.arg is not None
    }
    auto_index = [0]

    def _field(match: re.Match[str]) -> str:
        token = match.group(0)
        if token == "{{":
            return "{"
        if token == "}}":
            return "}"
        spec = match.group(1) or ""
        field_name = re.split(r"[!:]", spec, maxsplit=1)[0]
        if field_name == "":
            index = auto_index[0]
            auto_index[0] += 1
        elif field_name.isdigit():
            index = int(field_name)
        else:
            return keywords.get(field_name, "")
        return positional[index] if 0 <= index < len(positional) else ""

    return _FORMAT_FIELD_RE.sub(_field, template)


def _expr_literals(node: ast.AST, constants: dict[str, str]) -> list[str]:
    """Ordered string fragments an output call can emit."""
    if isinstance(node, ast.Constant):
        return [node.value] if isinstance(node.value, str) else []
    if isinstance(node, ast.Name):
        resolved = constants.get(node.id)
        return [resolved] if resolved is not None else []
    if isinstance(node, ast.JoinedStr):
        parts: list[str] = []
        for value in node.values:
            if isinstance(value, ast.FormattedValue):
                parts.extend(_expr_literals(value.value, constants))
            else:
                parts.extend(_expr_literals(value, constants))
        return parts
    if isinstance(node, ast.BinOp):
        return (
            _expr_literals(node.left, constants)
            + _expr_literals(node.right, constants)
        )
    if isinstance(node, ast.IfExp):
        return (
            _expr_literals(node.body, constants)
            + _expr_literals(node.orelse, constants)
        )
    if isinstance(node, ast.Call):
        formatted = _format_call_text(node, constants)
        if formatted is not None:
            return [formatted] if formatted else []
        parts = []
        if isinstance(node.func, ast.Attribute):
            parts.extend(_expr_literals(node.func.value, constants))
        for arg in node.args:
            parts.extend(_expr_literals(arg, constants))
        for keyword in node.keywords:
            parts.extend(_expr_literals(keyword.value, constants))
        return parts
    if isinstance(node, ast.Dict):
        parts = []
        for key in node.keys:
            if key is not None:
                parts.extend(_expr_literals(key, constants))
        for value in node.values:
            parts.extend(_expr_literals(value, constants))
        return parts
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        parts = []
        for element in node.elts:
            parts.extend(_expr_literals(element, constants))
        return parts
    return []


def _is_stdout_write(func: ast.AST) -> bool:
    """True only for ``sys.stdout.write`` / ``sys.stderr.write`` calls.

    P-402 review: any ``.write(...)`` receiver (a file handle, a builder) does
    not reach stdout, so counting its literals let a script satisfy the
    Stage-10 gate while Stage 12's stdout parser saw nothing.
    """
    if not (isinstance(func, ast.Attribute) and func.attr == "write"):
        return False
    receiver = func.value
    if isinstance(receiver, ast.Attribute) and receiver.attr in ("stdout", "stderr"):
        return isinstance(receiver.value, ast.Name) and receiver.value.id == "sys"
    return isinstance(receiver, ast.Name) and receiver.id in ("stdout", "stderr")


def _output_call_texts(code: str) -> list[str]:
    """Text each ``print`` / stdout ``write`` call can emit (static literals only)."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    constants = _string_constants(tree)
    texts: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        is_print = isinstance(func, ast.Name) and func.id == "print"
        is_write = _is_stdout_write(func)
        if not (is_print or is_write):
            continue
        fragments: list[str] = []
        for arg in node.args:
            fragments.extend(_expr_literals(arg, constants))
        if fragments:
            texts.append("".join(fragments))
    return texts


def metric_output_issues(
    main_code: str, metric: str,
) -> list[EntrypointIssue]:
    """P-402: require the declared primary-metric value line and METRICS_JSON.

    The prompt asks every entrypoint to print the canonical
    ``<metric>: <float>`` line and a ``METRICS_JSON:`` line.  Previously only
    the ``METRIC_DEF`` marker was enforced, so a script that printed per-
    condition names could pass Stage 10 and fail at Stage 12 with
    ``metric_missing``.  Literal, f-string, ``.format`` and name-assignment
    variants are accepted; comparisons use ``normalize_metric``.
    """
    name = str(metric or "").strip()
    code = str(main_code or "")
    if not name or not code.strip():
        return []
    try:
        ast.parse(code)
    except SyntaxError:
        return []
    outputs = _output_call_texts(code)
    normalized_metric = normalize_metric(name)
    value_re = re.compile(
        r"(?<![0-9a-z_])" + re.escape(normalized_metric) + r"\s*:"
    )
    has_value = False
    has_json = False
    for text in outputs:
        collapsed = re.sub(r"\s*:\s*", ":", text)
        normalized = normalize_metric(collapsed)
        if value_re.search(normalized):
            has_value = True
        if "METRICS_JSON:" in collapsed:
            has_json = True
    issues: list[EntrypointIssue] = []
    if not has_value:
        issues.append(EntrypointIssue(
            ENTRYPOINT_METRIC_VALUE_MISSING,
            f"main.py never prints the primary metric value line for {name!r}",
        ))
    if not has_json:
        issues.append(EntrypointIssue(
            ENTRYPOINT_METRICS_JSON_MISSING,
            "main.py never prints a METRICS_JSON: line",
        ))
    return issues


def entrypoint_issue_details(
    main_code: str, *, metric: str | None = None,
) -> list[EntrypointIssue]:
    """Structured form of :func:`entrypoint_issues` (B-38 M1).

    The detail strings are unchanged; the new module maps them to stable codes
    so the unified preflight and this helper cannot drift apart.

    P-402: when *metric* is supplied, also enforce the primary-metric value
    line and ``METRICS_JSON:`` output lines.
    """
    code = str(main_code or "")
    if not code.strip():
        return [EntrypointIssue("entrypoint_missing", "main.py is empty or missing")]
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [EntrypointIssue(
            "syntax_error",
            f"main.py has a syntax error: {exc.msg} (line {exc.lineno})",
        )]

    issues: list[EntrypointIssue] = []
    if not _has_main_guard(tree):
        issues.append(EntrypointIssue(
            "entrypoint_guard_missing",
            'main.py missing `if __name__ == "__main__":` block',
        ))
    if "METRIC_DEF" not in code:
        issues.append(EntrypointIssue(
            "entrypoint_metric_missing", "main.py never prints METRIC_DEF",
        ))
    # P-263: the metric-contract gate rejects silent handlers later, after the
    # stage has already spent hours.  Treat the same hard findings as an
    # entrypoint contract failure so the candidate is regenerated here.
    for finding in _scan_metric_source(code):
        if finding.severity != "fail":
            continue
        issues.append(EntrypointIssue(
            "entrypoint_silent_handler",
            f"main.py line {finding.line}: {finding.code} "
            f"({finding.detail}). Replace `except ...: pass` or a constant "
            "fallback with an explicit fallback value and a `WARN:` line on "
            "stderr; silent handlers are rejected.",
        ))
    if metric is not None:
        issues.extend(metric_output_issues(code, metric))
    return issues


def entrypoint_issues(main_code: str, *, metric: str | None = None) -> list[str]:
    """Reasons why ``main.py`` cannot serve as an experiment entrypoint.

    Empty list means the file satisfies the contract:
    it parses, has a ``__main__`` guard, prints ``METRIC_DEF``, and has no
    hard silent-failure handler (P-263).  When *metric* is supplied, the
    primary-metric value line and ``METRICS_JSON:`` output are also required.
    """
    return [
        issue.detail for issue in entrypoint_issue_details(main_code, metric=metric)
    ]


_ENTRYPOINT_MARKER_RE = re.compile(
    r"^(?:(?:#\s*)?(?:file\s*name|filename|file)\s*:\s*)?"
    r"(?:\./)?main(?:\.py)?\s*:?\s*$",
    re.IGNORECASE,
)


def strip_entrypoint_marker(code: str) -> str:
    """Drop a leading ``main.py`` / ``main.py:`` marker line from a reply.

    ``_strip_leading_filename_line`` already removes a bare ``main.py``; a
    trailing colon survived and became ``invalid syntax (line 1)`` in p318.
    Only leading lines that match the marker form are removed.
    """
    text = str(code or "")
    lines = text.splitlines()
    removed = False
    while lines and _ENTRYPOINT_MARKER_RE.match(lines[0].strip()):
        lines.pop(0)
        removed = True
    if not removed:
        return text
    return "\n".join(lines).lstrip("\n")


def annotate_silent_handlers(code: str) -> str | None:
    """Insert a ``WARN:`` line into handlers that only pass or return a constant.

    P-263 rejects silent handlers because they hide metric failures.  Rewriting
    the body keeps the original control flow but makes the failure visible;
    the scan only flags handlers whose body is a single statement.  Returns
    ``None`` when there is nothing to annotate or the rewrite would not parse.
    """
    source = str(code or "")
    if not source.strip():
        return None
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    findings = [
        finding
        for finding in _scan_metric_source(source)
        if finding.severity == "fail"
    ]
    if not findings:
        return None
    handlers = {
        getattr(node, "lineno", 0): node
        for node in ast.walk(tree)
        if isinstance(node, ast.ExceptHandler)
    }
    lines = source.splitlines(keepends=True)
    replacements: dict[int, str] = {}
    inserts: dict[int, str] = {}
    warn = (
        'print("WARN: suppressed exception in main.py", '
        'file=__import__("sys").stderr)'
    )
    for finding in findings:
        handler = handlers.get(finding.line)
        if handler is None or not handler.body:
            continue
        stmt = handler.body[0]
        if stmt.lineno == handler.lineno:
            # Inline body (``except Exception: pass``) — split the line.
            line = lines[handler.lineno - 1]
            head = line[: stmt.col_offset].rstrip()
            body = line[stmt.col_offset:].strip()
            indent = " " * (handler.col_offset + 4)
            replacements[handler.lineno] = (
                f"{head}\n{indent}{warn}\n{indent}{body}\n"
            )
        else:
            indent = " " * stmt.col_offset
            inserts[stmt.lineno] = f"{indent}{warn}\n"
    if not replacements and not inserts:
        return None
    out: list[str] = []
    for number, line in enumerate(lines, 1):
        out.append(replacements.get(number, line))
        if number in inserts:
            out.append(inserts[number])
    rewritten = "".join(out)
    try:
        ast.parse(rewritten)
    except SyntaxError:
        return None
    return rewritten


def patch_entrypoint_guard(code: str, metric: str) -> str | None:
    """P-231 (D-1): append the missing guard instead of regenerating main.py.

    Regenerating a blueprint-complete ``main.py`` with a "thin driver" prompt
    destroys the symbols the blueprint declares for that file (run O: a
    362-line file that satisfied the symbol contract was replaced by a
    101-line stub).  Adding ``if __name__ == "__main__": <entry>()`` is a
    structural fix that costs no tokens and cannot remove code.

    Returns ``None`` when no safe patch exists — the file does not parse,
    already has a guard, or exposes no module-level zero-argument entry
    callable — so the caller falls back to the LLM regeneration path.

    ``METRIC_DEF`` is only injected as a *definition* line.  The measured
    value is printed only when the entry callable returns a mapping that
    actually contains the metric; a fabricated number would let a broken
    experiment pass the evidence gate.
    """
    source = str(code or "")
    if not source.strip():
        return None
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    if _has_main_guard(tree):
        return None
    entry = _entry_callable(tree)
    if entry is None:
        return None

    if "METRIC_DEF" in source:
        block = f'\n\nif __name__ == "__main__":\n    {entry}()\n'
    else:
        block = (
            "\n\nif __name__ == \"__main__\":\n"
            f"    _result = {entry}()\n"
            f"    print(\"METRIC_DEF: {metric} | direction=higher "
            "| desc=auto-guard\")\n"
            f"    if isinstance(_result, dict) and {metric!r} in _result:\n"
            f"        print(f\"{metric}: {{float(_result[{metric!r}]):.6f}}\")\n"
        )
    return source.rstrip("\n") + block


def summarize_modules(
    files: Mapping[str, str], *, max_names: int = 40,
) -> str:
    """List top-level names per module so the entrypoint can import them."""
    lines: list[str] = []
    for name, code in files.items():
        if name == "main.py" or not name.endswith(".py") or not code:
            continue
        try:
            tree = ast.parse(code)
        except SyntaxError:
            lines.append(f"- {name}: <syntax error>")
            continue
        names: list[str] = []
        for node in tree.body:
            if isinstance(
                node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef),
            ):
                names.append(node.name)
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id.isupper():
                        names.append(target.id)
        lines.append(f"- {name}: " + (", ".join(names[:max_names]) or "(no top-level names)"))
    return "\n".join(lines) or "(no modules)"


def build_entrypoint_prompt(
    *,
    topic: str,
    metric: str,
    files: Mapping[str, str],
    exp_plan: str = "",
    previous_issues: list[str] | None = None,
    symbol_contract: str = "",
) -> str:
    """Prompt asking the model for one complete, runnable ``main.py``.

    ``symbol_contract`` is the blueprint's declared-symbol block for this file
    (P-231 D-2).  Without it the model cannot know which names the file must
    define, and the "thin driver" rule below makes losing them unavoidable.
    """
    modules = summarize_modules(files)
    plan_excerpt = (exp_plan or "").strip()[:1200]
    metric_line, value_line = canonical_metric_lines(metric)
    parts = [
        "Write ONLY the file `main.py` for an experiment package.",
        "",
        f"Research topic: {topic}",
        f"Primary metric: {metric}",
        "",
        "The other generated modules are:",
        modules,
    ]
    if symbol_contract:
        parts += [
            "",
            "SYMBOL CONTRACT — `main.py` MUST define every name below in this "
            "file; the blueprint assigns them to main.py, so they are not "
            "available from the other modules:",
            symbol_contract,
        ]
    parts += [
        "",
        "## Metric lines (copy both verbatim — the gate compares exactly)",
        "```python",
        metric_line,
        value_line,
        "```",
        "",
        "HARD REQUIREMENTS (the file is rejected if any is missing):",
        '1. End with an `if __name__ == "__main__":` block that calls a real '
        'function, e.g. `if __name__ == "__main__":\\n    main()`.',
        "2. Print exactly one machine-readable line describing the metric, "
        f"starting with `METRIC_DEF:` — e.g. "
        f'print("METRIC_DEF: {metric} | direction=higher | desc=...").',
        f"3. Print the final value as `{metric}: <float>` so it can be parsed.",
        (
            "4. Import the existing modules listed above and CALL their "
            "functions instead of copying their code. The SYMBOL CONTRACT is "
            "the exception: names listed there belong to main.py and must be "
            "implemented here."
            if symbol_contract else
            "4. Import the existing modules listed above and CALL their "
            "functions. Do NOT re-implement their classes or copy their code "
            "— this file is only a thin driver."
        ),
        f"5. Keep the file at most {MAX_ENTRYPOINT_LINES} lines. A longer file "
        "will be truncated and rejected.",
        "6. The file MUST be complete: no placeholders, no TODO, no truncated "
        "string literals, and no trailing unfinished statement.",
        "7. Keep it runnable on CPU with the packages already used by the "
        "other modules (numpy/scipy/pandas by default).",
        "8. Output a single ```python code block containing the whole file.",
        "9. After the final metric line, print exactly one machine-readable "
        "`METRICS_JSON:` line with compact JSON: "
        '{\"metric\": <name>, \"value\": <float>, \"n_eval\": <int>, '
        '\"per_condition\": {<name>: <float>}, \"source\": \"measured\", '
        '\"aggregation\": \"mean\"}. '
        "Compute value as the macro mean of per-condition means over the "
        "plan's declared conditions; per_condition must contain those condition "
        "names; n_eval is the total number of underlying evaluation records. "
        "The value MUST be measured; never print a fallback zero. Both the "
        f"`{metric}: <float>` line and the `METRICS_JSON:` line are required; "
        "omitting either is rejected by the entrypoint gate and returned for "
        "repair.",
        "10. If a module defines monitor hooks (`fit_calibration`/`score` or "
        "`evaluate_monitor`), call it using the dict returned by that "
        "module's `build_monitor_inputs(dataset, config)` when the helper "
        "exists, so probes and runtime pass the same inputs.",
        "11. NEVER use a silent exception handler (`except Exception: pass`, "
        "bare `except: pass`, or `except ...: return 0/None`). On failure set "
        "an explicit fallback value and print a `WARN: <reason>` line to "
        "stderr; the metric contract gate rejects silent handlers.",
    ]
    if plan_excerpt:
        parts += ["", "Experiment plan excerpt:", plan_excerpt]
    if previous_issues:
        parts += [
            "",
            "Your previous attempt was rejected for these reasons:",
            *[f"- {issue}" for issue in previous_issues],
            "Return a corrected, complete file.",
        ]
    return "\n".join(parts)


_SYNTH_TEMPLATE = '''"""Auto-generated entrypoint (B-30 fallback).

The model did not produce a runnable main.py, so this thin driver imports
`%(module)s` and calls `%(fn)s`.
"""
from __future__ import annotations

import json as _json
import %(module)s as _impl

METRIC = %(metric_repr)s


def main() -> None:
    # B-38 M1: the name is a literal so the write-gate/evidence parsers can
    # read it; the dynamic METRIC value is only used for the measured line.
    print("METRIC_DEF: %(metric)s | direction=higher | desc=auto-generated driver")
    value = None
    fn = getattr(_impl, %(fn_repr)s, None)
    if callable(fn):
        value = fn()
    if isinstance(value, dict):
        value = value.get(METRIC, next(iter(value.values()), float("nan")))
    try:
        _numeric = float(value)
    except (TypeError, ValueError):
        _numeric = float("nan")
    print(f"%(metric)s: {_numeric:.6f}")
    # P-402 review: the fallback driver measures one scalar from a single
    # call; it has no evaluation-record count or per-condition breakdown, so
    # it must not invent ``n_eval`` / ``per_condition`` that Stage 12 would
    # record as contract evidence.
    print("METRICS_JSON: " + _json.dumps({
        "metric": METRIC,
        "value": _numeric,
        "source": "synthesized_driver",
    }))


if __name__ == "__main__":
    main()
'''


def canonical_metric_lines(metric: str) -> tuple[str, str]:
    """P-342: exact lines the entrypoint must print, copy-paste ready.

    The gate compares names exactly after ``normalize_metric``; giving the model
    the literal removes the ``Change-point`` vs ``Change-point detection F1
    score`` class of rejection without weakening the comparison.
    """
    name = str(metric or "").strip()
    metric_def = json.dumps(
        f"METRIC_DEF: {name} | direction=higher | desc=measured",
    )
    return (
        f"print({metric_def})",
        f'print(f"{name}: {{value:.6f}}")',
    )


def synthesize_entrypoint(
    files: Mapping[str, str], metric: str, *, last_good: str | None = None,
) -> str | None:
    """B-30: build a minimal driver when the model cannot produce ``main.py``.

    Picks the first module exposing a conventional entry function
    (``main``/``run``/``train``/...) and calls it.  Returns ``None`` when no
    module exposes one, so callers keep failing loudly instead of shipping a
    fake entrypoint.

    P-342: ``last_good`` wins when it still satisfies the contract, and only
    zero-argument callables are eligible (``train_model(config, dataset)`` is
    skipped rather than called with guessed arguments).
    """
    if last_good and not entrypoint_issues(last_good, metric=metric or None):
        return last_good
    candidates: list[tuple[int, str, str]] = []
    for name, code in files.items():
        if name == "main.py" or not name.endswith(".py") or not code:
            continue
        try:
            tree = ast.parse(code)
        except SyntaxError:
            continue
        funcs = {
            node.name
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and _zero_arg_callable(node)
        }
        for rank, fn in enumerate(_ENTRY_CALLABLES):
            if fn in funcs:
                candidates.append((rank, name[:-3], fn))
                break
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]))
    _, module, fn = candidates[0]
    return _SYNTH_TEMPLATE % {
        "module": module,
        "fn": fn,
        "fn_repr": repr(fn),
        "metric": metric,
        "metric_repr": repr(metric),
    }
