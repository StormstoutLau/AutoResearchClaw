#!/usr/bin/env python3
"""P-237 A/B baseline: whole-file + retry vs skeleton + per-unit fill.

The experiment is intentionally self-contained: it does not import the
pipeline, so the same harness can run offline (scripted budget cap) and
against an OpenAI-compatible endpoint.  Both arms receive the same contract
and are judged by the same checks:

* ``ast.parse`` on the assembled module;
* required classes/functions and method surface;
* signature drift against the skeleton;
* an in-process behavioural smoke test (create/update/summary/reset/aggregate);
* calls, completion tokens, truncations and wall time.

Arms:
    whole_cont  whole file at 4096 tokens, then continuation prompts
    whole32     whole file at 4096, retry the same prompt at 32768
    skeleton    skeleton at 8192, then one fill call per stub unit

Usage:
    python tools/ab_p237/run_ab.py --offline --reps 1
    python tools/ab_p237/run_ab.py --arm whole_cont whole32 skeleton --reps 1
    python tools/ab_p237/run_ab.py --model deepseek/deepseek-chat-v3.1 --reps 1 \
        --report spec/arc-stage10-skeleton-generation/ab-baseline.json

The real mode reads ``OPENROUTER_API_KEY`` (or ``--api-key-env``) and never
prints the key.
"""
from __future__ import annotations

import argparse
import ast
import json
import math
import os
import re
import statistics
import sys
import tempfile
import textwrap
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REPORT = ROOT / "spec" / "arc-stage10-skeleton-generation" / "ab-baseline.json"

SYSTEM = "You are a senior Python engineer. Return only code, no explanations."

CONTRACT = """\
Create `monitors.py` for a training dashboard. Standard library only.

Required top-level names:
- class BaseMonitor: __init__(self, name="base"), update(self, state: dict) -> None,
  reset(self) -> None, summary(self) -> dict
- class LossMonitor(BaseMonitor): tracks "loss"
- class GradientMonitor(BaseMonitor): tracks "grad_norm"
- class MetricMonitor(BaseMonitor): __init__(self, metric="accuracy"); tracks metric
- class EarlyStoppingMonitor(BaseMonitor): __init__(self, patience=3); tracks "loss"
- class LRMonitor(BaseMonitor): __init__(self, name="lr"); tracks "lr"
- class ThroughputMonitor(BaseMonitor): __init__(self, name="throughput");
  tracks "throughput"
- class PerplexityMonitor(BaseMonitor): __init__(self, name="perplexity");
  tracks "perplexity"
- class AUCMonitor(BaseMonitor): __init__(self, name="auc"); tracks "auc"
- def create_monitors(config: dict) -> list
- def aggregate(summaries: list[dict]) -> dict
- def parse_metrics(text: str) -> list[str]
- def format_table(rows: list[dict]) -> str
- def should_warn(summary: dict) -> bool

Behaviour:
- update(state) records finite numeric values from the monitor's own key,
  ignoring None/NaN/Inf.
- summary() returns {"name": str, "count": int, "mean": float, "min": float,
  "max": float, "last": float}; empty history returns zeros.
- reset() clears history.
- every subclass also defines `advise(self) -> str` (one-line recommendation
  derived from the history) and `summary_extra(self) -> dict` (at most two
  extra numeric keys merged into summary()).
- create_monitors({"metrics": ["accuracy", "f1"], "patience": 3}) returns five
  monitors: LossMonitor, GradientMonitor, MetricMonitor("accuracy"),
  MetricMonitor("f1"), EarlyStoppingMonitor(3).
- aggregate(summaries) averages every numeric key, ignoring booleans.
- parse_metrics("Accuracy, f1  accuracy") -> ["accuracy", "f1"] (split on commas
  and whitespace, lowercase, de-duplicated, order preserved).
- format_table(rows) renders a header line plus one fixed-width line per row.
- should_warn(summary) is True when count > 0 and mean <= 0.
- Docstrings are required on every class and function.
"""

WHOLE_PROMPT = CONTRACT + """
Write the COMPLETE file. Output exactly one fenced block:
```filename:monitors.py
<full file>
```
"""

CONTINUE_PROMPT = """\
Your previous answer was cut off by the token limit. Continue the SAME file at
exactly the point where it stopped. Output only the remaining lines: no repeated
lines, no fence, no commentary.

Already emitted (tail):
"""

SKELETON_PROMPT = CONTRACT + """
SKELETON ONLY. Output imports, module constants, the complete BaseMonitor
implementation, and every remaining class/function declaration with type hints
and short docstrings. Every remaining class/function body must be exactly
`raise NotImplementedError`. Do not implement their logic.
Output exactly one fenced block:
```filename:monitors.py
<skeleton>
```
"""

def build_fill_prompt(qualname: str, skeleton: str) -> str:
    """Fill prompt = contract + skeleton + unit request (no str.format: code has braces)."""
    return (
        CONTRACT
        + "\nBODY FOR " + qualname + "\n\nCurrent skeleton:\n"
        + "```filename:monitors.py\n" + skeleton + "```\n\n"
        + "Return the complete indented body of `" + qualname + "`: no signature, "
        "no class wrapper, no fences, no explanation, and never `pass` or "
        "`raise NotImplementedError`.\n"
    )

CLASS_SPECS = [
    ("BaseMonitor", None, ("__init__", "update", "reset", "summary")),
    ("LossMonitor", "BaseMonitor", ("__init__", "update", "advise", "summary_extra")),
    ("GradientMonitor", "BaseMonitor",
     ("__init__", "update", "advise", "summary_extra")),
    ("MetricMonitor", "BaseMonitor",
     ("__init__", "update", "advise", "summary_extra")),
    ("EarlyStoppingMonitor", "BaseMonitor",
     ("__init__", "update", "advise", "summary_extra")),
    ("LRMonitor", "BaseMonitor", ("__init__", "update", "advise", "summary_extra")),
    ("ThroughputMonitor", "BaseMonitor",
     ("__init__", "update", "advise", "summary_extra")),
    ("PerplexityMonitor", "BaseMonitor",
     ("__init__", "update", "advise", "summary_extra")),
    ("AUCMonitor", "BaseMonitor", ("__init__", "update", "advise", "summary_extra")),
]
CONTRACT_CLASSES = [name for name, _, _ in CLASS_SPECS]
CONTRACT_FUNCS = [
    "create_monitors", "aggregate", "parse_metrics", "format_table", "should_warn",
]


@dataclass
class Resp:
    content: str
    truncated: bool = False
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


@dataclass
class Unit:
    qualname: str
    indent: int
    start: int
    end: int
    args: str = ""
    returns: str = ""


@dataclass
class RunResult:
    arm: str
    rep: int
    calls: int = 0
    truncations: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    chars: int = 0
    wall_s: float = 0.0
    ast_ok: bool = False
    contract_ok: bool = False
    smoke_ok: bool = False
    signature_drift: int = 0
    units: int = 0
    error: str = ""
    extra: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "arm": self.arm,
            "rep": self.rep,
            "calls": self.calls,
            "truncations": self.truncations,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "chars": self.chars,
            "wall_s": round(self.wall_s, 2),
            "ast_ok": self.ast_ok,
            "contract_ok": self.contract_ok,
            "smoke_ok": self.smoke_ok,
            "signature_drift": self.signature_drift,
            "units": self.units,
            "error": self.error,
            "extra": self.extra,
        }


class OpenRouterClient:
    def __init__(self, model: str, api_key: str,
                 base_url: str = "https://openrouter.ai/api/v1",
                 raw_dir: Path | None = None, label: str = "") -> None:
        self.model = model
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.raw_dir = raw_dir
        self.label = label or "run"
        self.seq = 0

    def _dump(self, max_tokens: int, resp: Resp) -> None:
        if self.raw_dir is None:
            return
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.seq += 1
        path = self.raw_dir / f"{self.label}-{self.seq:02d}-{max_tokens}.md"
        path.write_text(
            f"<!-- model={resp.model} truncated={resp.truncated} "
            f"completion_tokens={resp.completion_tokens} -->\n"
            + resp.content,
            encoding="utf-8",
        )

    def complete(self, system: str, user: str, max_tokens: int) -> Resp:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.2,
        }
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
        )
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                with urllib.request.urlopen(request, timeout=240) as response:
                    data = json.load(response)
                choice = (data.get("choices") or [{}])[0]
                message = choice.get("message") or {}
                usage = data.get("usage") or {}
                finish = str(choice.get("finish_reason") or "")
                resp = Resp(
                    content=str(message.get("content") or ""),
                    truncated=finish == "length",
                    model=str(data.get("model") or self.model),
                    prompt_tokens=int(usage.get("prompt_tokens") or 0),
                    completion_tokens=int(usage.get("completion_tokens") or 0),
                    total_tokens=int(usage.get("total_tokens") or 0),
                )
                self._dump(max_tokens, resp)
                return resp
            except Exception as exc:  # noqa: BLE001 - retry once on transport
                last_error = exc
                time.sleep(2 + attempt)
        raise RuntimeError(f"OpenRouter call failed: {last_error}")


class ScriptedClient:
    """Deterministic offline model with a hard output cap (chars)."""

    def __init__(self, whole: str, skeleton: str, bodies: dict[str, str],
                 cap_chars: int) -> None:
        self.whole = whole
        self.skeleton = skeleton
        self.bodies = bodies
        self.cap_chars = cap_chars
        self.emitted = 0

    def complete(self, system: str, user: str, max_tokens: int) -> Resp:
        cap = min(self.cap_chars, max_tokens * 4)
        whole_reply = False
        if "SKELETON ONLY" in user:
            content = self.skeleton
        elif user.startswith(CONTINUE_PROMPT):
            content = self.whole[self.emitted:]
            whole_reply = True
        else:
            match = re.search(r"BODY FOR ([A-Za-z_][\w.]*)", user)
            if match:
                content = self.bodies.get(match.group(1), "")
            else:
                content = self.whole
                whole_reply = True
        truncated = len(content) > cap
        chunk = content[:cap] if truncated else content
        if whole_reply:
            self.emitted += len(chunk)
        return Resp(
            content=chunk,
            truncated=truncated,
            model="scripted",
            completion_tokens=len(content) // 4,
        )


def _parses(text: str) -> bool:
    try:
        ast.parse(text)
        return True
    except SyntaxError:
        pass
    try:
        ast.parse("def _p237_ctx():\n" + textwrap.indent(text, "    "))
        return True
    except SyntaxError:
        return False


def extract_code(text: str) -> str:
    # Strip newlines only: a leading ``str.strip()`` would remove the first
    # line's indentation and make a uniformly indented body un-dedentable.
    value = str(text or "").strip("\n")
    lines = value.splitlines()
    opening = None
    for index, line in enumerate(lines):
        if line.strip().startswith("```"):
            opening = index
            break
    if opening is not None:
        body: list[str] = []
        for line in lines[opening + 1:]:
            if line.strip().startswith("```"):
                break
            body.append(line)
        value = "\n".join(body)
    dedented = textwrap.dedent(value).strip("\n")
    # A body or a bare module often starts with a statement that is not
    # ``def/class/import``; only strip a preamble when the text does not parse.
    if _parses(dedented):
        return dedented + "\n"
    lines = value.splitlines()
    for index, line in enumerate(lines):
        stripped = line.strip()
        if (
            stripped.startswith(("import ", "from ", "def ", "class ", "@", "#",
                                '"""', "'''"))
            or re.match(r"^[A-Za-z_]\w*\s*(?::[^=]+)?=", stripped)
        ):
            return "\n".join(lines[index:]).strip("\n") + "\n"
    return "\n".join(lines).strip("\n") + "\n"


def _signature(node: ast.AST) -> str:
    args = getattr(node, "args", None)
    if args is None:
        return ""
    try:
        return ast.unparse(args) + " -> " + (
            ast.unparse(node.returns) if node.returns else ""
        )
    except Exception:  # noqa: BLE001
        return ""


def _stub_statement(node: ast.AST) -> ast.stmt | None:
    """Return the single stub statement, ignoring a leading docstring."""
    body = list(getattr(node, "body", []))
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        body = body[1:]
    if len(body) != 1:
        return None
    statement = body[0]
    if isinstance(statement, (ast.Raise, ast.Pass)):
        return statement
    if (
        isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Constant)
        and statement.value.value is Ellipsis
    ):
        return statement
    return None


def collect_units(skeleton: str) -> list[Unit]:
    tree = ast.parse(skeleton)
    units: list[Unit] = []

    def visit(nodes, prefix: str) -> None:
        for node in nodes:
            if isinstance(node, ast.ClassDef):
                visit(node.body, prefix + node.name + ".")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                statement = _stub_statement(node)
                if statement is not None:
                    units.append(Unit(
                        qualname=prefix + node.name,
                        indent=int(statement.col_offset),
                        start=int(statement.lineno),
                        end=int(getattr(node, "end_lineno", statement.lineno)),
                        args=_signature(node),
                        returns="",
                    ))

    visit(tree.body, "")
    return units


def normalize_body(text: str, indent: int) -> list[str]:
    code = extract_code(text)
    stripped = code.lstrip()
    if re.match(r"^(async\s+)?def\s|^class\s", stripped):
        raise ValueError("signature returned instead of body")
    body = textwrap.dedent(code).strip("\n")
    if not body.strip():
        raise ValueError("empty body")
    ast.parse("def _p237_ctx():\n" + textwrap.indent(body, "    "))
    return [
        (" " * indent + line) if line.strip() else ""
        for line in body.splitlines()
    ]


def assemble(skeleton: str, bodies: dict[str, list[str]]) -> str:
    lines = skeleton.splitlines()
    units = collect_units(skeleton)
    for unit in sorted(units, key=lambda item: item.start, reverse=True):
        replacement = bodies.get(unit.qualname)
        if replacement is None:
            continue
        lines[unit.start - 1:unit.end] = replacement
    return "\n".join(lines) + "\n"


def _inherited_methods(cls: ast.ClassDef,
                       classes: dict[str, ast.ClassDef],
                       seen: set[str] | None = None) -> set[str]:
    """Method names defined by ``cls`` or by any base declared in the module."""
    seen = seen or set()
    names = {
        n.name for n in cls.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    for base in cls.bases:
        if isinstance(base, ast.Name) and base.id in classes:
            if base.id not in seen:
                seen.add(base.id)
                names |= _inherited_methods(classes[base.id], classes, seen)
    return names


def check_contract(code: str) -> tuple[bool, str]:
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return False, f"syntax_error: {exc.msg}"
    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    missing = [name for name in CONTRACT_CLASSES if name not in classes]
    if missing:
        return False, f"missing classes: {missing}"
    for name, _, methods in CLASS_SPECS:
        lost = set(methods) - _inherited_methods(classes[name], classes)
        if lost:
            return False, f"{name} missing methods: {sorted(lost)}"
    funcs = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    missing_funcs = [name for name in CONTRACT_FUNCS if name not in funcs]
    if missing_funcs:
        return False, f"missing functions: {missing_funcs}"
    return True, ""


def signature_drift(skeleton: str, code: str) -> int:
    before = {
        unit.qualname: unit.args for unit in collect_units(skeleton)
    }
    if not before:
        return 0
    tree = ast.parse(code)
    after: dict[str, str] = {}

    def visit(nodes, prefix: str) -> None:
        for node in nodes:
            if isinstance(node, ast.ClassDef):
                visit(node.body, prefix + node.name + ".")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                after[prefix + node.name] = _signature(node)

    visit(tree.body, "")
    return sum(
        1 for name, signature in before.items()
        if name in after and after[name] != signature
    )


SMOKE = """
monitors = create_monitors({"metrics": ["accuracy", "f1"], "patience": 2})
assert len(monitors) == 5, len(monitors)
names = [getattr(m, "name", type(m).__name__) for m in monitors]
assert all(isinstance(n, str) and n for n in names), names
state = {"loss": 1.5, "grad_norm": 0.7, "step": 1, "accuracy": 0.8, "f1": 0.6}
summaries = []
for monitor in monitors:
    monitor.update(state)
    monitor.update({"loss": float("nan"), "grad_norm": float("inf")})
    summary = monitor.summary()
    assert isinstance(summary, dict), summary
    assert "name" in summary and "count" in summary, summary
    summaries.append(summary)
aggregated = aggregate(summaries)
assert isinstance(aggregated, dict) and aggregated, aggregated
for monitor in monitors:
    monitor.reset()
    assert monitor.summary()["count"] == 0
assert parse_metrics("Accuracy, f1  accuracy") == ["accuracy", "f1"]
assert isinstance(format_table(summaries), str) and format_table(summaries)
assert not should_warn({"count": 0, "mean": 0.0})
assert should_warn({"count": 2, "mean": -1.0})
for cls in (LossMonitor, GradientMonitor, MetricMonitor, EarlyStoppingMonitor,
            LRMonitor, ThroughputMonitor, PerplexityMonitor, AUCMonitor):
    instance = cls()
    instance.update(state)
    assert isinstance(instance.advise(), str) and instance.advise()
    assert isinstance(instance.summary_extra(), dict)
"""


def smoke_test(code: str) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="ab-p237-") as tmp:
        path = Path(tmp) / "monitors.py"
        path.write_text(code, encoding="utf-8")
        sys.path.insert(0, tmp)
        try:
            import importlib
            module = importlib.import_module("monitors")
            namespace = vars(module)
            exec(compile(SMOKE, "<smoke>", "exec"), namespace)  # noqa: S102
            return True, ""
        except Exception as exc:  # noqa: BLE001 - experiment records failures
            return False, f"{type(exc).__name__}: {exc}"
        finally:
            sys.path.pop(0)
            sys.modules.pop("monitors", None)


def evaluate(result: RunResult, code: str,
             skeleton: str | None = None) -> RunResult:
    result.chars = len(code)
    if not code.strip():
        result.error = result.error or "empty"
        return result
    try:
        ast.parse(code)
        result.ast_ok = True
    except SyntaxError as exc:
        result.error = f"syntax_error: {exc.msg} (line {exc.lineno})"
        return result
    if skeleton is not None:
        result.signature_drift = signature_drift(skeleton, code)
    result.contract_ok, why = check_contract(code)
    if not result.contract_ok:
        result.error = why
        return result
    result.smoke_ok, why = smoke_test(code)
    if not result.smoke_ok:
        result.error = why
    return result


def _absorb(result: RunResult, resp: Resp) -> Resp:
    result.calls += 1
    result.prompt_tokens += resp.prompt_tokens
    result.completion_tokens += resp.completion_tokens
    result.truncations += int(resp.truncated)
    return resp


def run_whole(budget: int, retry_budget: int, client, arm: str,
              rep: int) -> RunResult:
    result = RunResult(arm=arm, rep=rep)
    started = time.time()
    resp = _absorb(result, client.complete(SYSTEM, WHOLE_PROMPT, budget))
    if resp.truncated:
        resp = _absorb(result, client.complete(SYSTEM, WHOLE_PROMPT, retry_budget))
    result.wall_s = time.time() - started
    if resp.truncated:
        result.error = "truncated_after_retry"
        return result
    return evaluate(result, extract_code(resp.content))


def run_whole_cont(client, rep: int, budget: int = 4096,
                   max_continuations: int = 3) -> RunResult:
    """Whole-file generation with P-235-style continuation splicing."""
    result = RunResult(arm="whole_cont", rep=rep)
    started = time.time()
    resp = _absorb(result, client.complete(SYSTEM, WHOLE_PROMPT, budget))
    text = resp.content
    continuations = 0
    while resp.truncated and continuations < max_continuations:
        tail = "\n".join(text.splitlines()[-60:])
        resp = _absorb(
            result,
            client.complete(SYSTEM, CONTINUE_PROMPT + tail + "\n", budget),
        )
        continuation = resp.content
        if continuation.lstrip().startswith("```"):
            continuation = continuation.lstrip()[3:]
        text += continuation
        continuations += 1
    result.extra["continuations"] = continuations
    result.wall_s = time.time() - started
    if resp.truncated:
        result.error = "truncated_after_continuations"
        return result
    return evaluate(result, extract_code(text))


def run_skeleton(client, rep: int, fill_budget: int = 1536) -> RunResult:
    result = RunResult(arm="skeleton", rep=rep)
    started = time.time()
    resp = _absorb(result, client.complete(SYSTEM, SKELETON_PROMPT, 8192))
    if resp.truncated:
        result.wall_s = time.time() - started
        result.error = "skeleton_truncated"
        return result
    skeleton = extract_code(resp.content)
    result.chars = len(skeleton)
    try:
        units = collect_units(skeleton)
    except SyntaxError as exc:
        result.wall_s = time.time() - started
        result.error = f"skeleton_syntax_error: {exc.msg}"
        return result
    result.units = len(units)
    if not units:
        result.wall_s = time.time() - started
        result.error = "skeleton_has_no_stubs"
        return result
    bodies: dict[str, list[str]] = {}
    failures: list[str] = []
    for unit in units:
        prompt = build_fill_prompt(unit.qualname, skeleton)
        body_resp = _absorb(result, client.complete(SYSTEM, prompt, fill_budget))
        if body_resp.truncated:
            failures.append(f"{unit.qualname}: truncated")
            continue
        try:
            bodies[unit.qualname] = normalize_body(
                body_resp.content, unit.indent,
            )
        except (ValueError, SyntaxError) as exc:
            failures.append(f"{unit.qualname}: {exc.__class__.__name__}: {exc}")
    code = assemble(skeleton, bodies)
    result.wall_s = time.time() - started
    result.extra["fill_failures"] = failures
    return evaluate(result, code, skeleton=skeleton)


# ---------------------------------------------------------------- offline fixture

def offline_fixture() -> tuple[str, str, dict[str, str]]:
    """Return (whole, skeleton, bodies) for the 9-class contract.

    The skeleton keeps a complete ``BaseMonitor`` and stubs every other unit,
    so the scripted client can exercise skeleton+fill without an LLM.
    """
    module_doc = '''"""Training monitors for the experiment dashboard.

Dependency-free history tracking for training signals.  Each monitor exposes
``update``/``summary``/``reset``; the dashboard calls ``create_monitors`` once
per run and ``aggregate`` after every epoch.
"""

from __future__ import annotations

import math
from typing import Any

DEFAULT_METRICS = ("accuracy", "f1")


'''
    base = '''class BaseMonitor:
    """Store finite numeric history for one named signal."""

    def __init__(self, name: str = "base") -> None:
        """Create a monitor for ``name`` with empty history."""
        self.name = name
        self._history: list[float] = []
        self._steps: list[int] = []

    def update(self, state: dict) -> None:
        """Record one finite numeric value from ``state``, ignoring NaN/Inf."""
        value = state.get(self.name, state.get("value"))
        if value is None:
            return
        try:
            number = float(value)
        except (TypeError, ValueError):
            return
        if math.isnan(number) or math.isinf(number):
            return
        self._history.append(number)
        self._steps.append(int(state.get("step", len(self._steps))))

    def reset(self) -> None:
        """Clear all recorded values."""
        self._history.clear()
        self._steps.clear()

    def summary(self) -> dict:
        """Return count/mean/min/max/last for the recorded values."""
        if not self._history:
            return {
                "name": self.name,
                "count": 0,
                "mean": 0.0,
                "min": 0.0,
                "max": 0.0,
                "last": 0.0,
            }
        return {
            "name": self.name,
            "count": len(self._history),
            "mean": sum(self._history) / len(self._history),
            "min": min(self._history),
            "max": max(self._history),
            "last": self._history[-1],
        }


'''

    stub_methods = (
        "    def update(self, state: dict) -> None:\n"
        "        raise NotImplementedError\n\n"
        "    def advise(self) -> str:\n"
        "        raise NotImplementedError\n\n"
        "    def summary_extra(self) -> dict:\n"
        "        raise NotImplementedError\n\n\n"
    )
    signals = [
        ("LossMonitor", "Track the training loss.", "loss"),
        ("GradientMonitor", "Track the gradient norm.", "grad_norm"),
        ("LRMonitor", "Track the learning rate.", "lr"),
        ("ThroughputMonitor", "Track samples per second.", "throughput"),
        ("PerplexityMonitor", "Track validation perplexity.", "perplexity"),
        ("AUCMonitor", "Track the validation AUC.", "auc"),
    ]
    blocks: list[str] = []
    bodies: dict[str, str] = {}
    for name, doc, key in signals:
        blocks.append(
            f'class {name}(BaseMonitor):\n    """{doc}"""\n\n'
            f'    def __init__(self, name: str = "{key}") -> None:\n'
            "        raise NotImplementedError\n\n" + stub_methods
        )
        bodies[f"{name}.__init__"] = f'super().__init__("{key}")'
        bodies[f"{name}.update"] = (
            f'super().update({{"{key}": state.get("{key}"), '
            '"step": state.get("step", len(self._history))})'
        )
        bodies[f"{name}.advise"] = (
            'mean = self.summary()["mean"]\n'
            'return f"{self.name}: {mean:.4f}"'
        )
        bodies[f"{name}.summary_extra"] = "return {}"
    blocks.append(
        'class MetricMonitor(BaseMonitor):\n'
        '    """Track one configured metric."""\n\n'
        '    def __init__(self, metric: str = "accuracy") -> None:\n'
        "        raise NotImplementedError\n\n" + stub_methods
    )
    bodies["MetricMonitor.__init__"] = "super().__init__(metric)"
    bodies["MetricMonitor.update"] = (
        "super().update({self.name: state.get(self.name), "
        '"step": state.get("step", len(self._history))})'
    )
    bodies["MetricMonitor.advise"] = (
        'mean = self.summary()["mean"]\n'
        'return f"{self.name}: {mean:.4f}"'
    )
    bodies["MetricMonitor.summary_extra"] = "return {}"
    blocks.append(
        'class EarlyStoppingMonitor(BaseMonitor):\n'
        '    """Track loss and stop when it stalls."""\n\n'
        "    def __init__(self, patience: int = 3) -> None:\n"
        "        raise NotImplementedError\n\n" + stub_methods
    )
    bodies["EarlyStoppingMonitor.__init__"] = (
        'super().__init__("loss")\n'
        "self.patience = max(1, int(patience))\n"
        "self.should_stop = False\n"
        "self._stale = 0\n"
        'self._best = float("inf")'
    )
    bodies["EarlyStoppingMonitor.update"] = (
        'super().update({"loss": state.get("loss"), '
        '"step": state.get("step", len(self._history))})\n'
        "if not self._history:\n"
        "    return\n"
        "current = self._history[-1]\n"
        "if current < self._best:\n"
        "    self._best = current\n"
        "    self._stale = 0\n"
        "else:\n"
        "    self._stale += 1\n"
        "self.should_stop = self._stale >= self.patience"
    )
    bodies["EarlyStoppingMonitor.advise"] = (
        'return "stop" if self.should_stop else "continue"'
    )
    bodies["EarlyStoppingMonitor.summary_extra"] = (
        'return {"patience": self.patience, "stale": self._stale}'
    )
    funcs = '''def create_monitors(config: dict) -> list:
    raise NotImplementedError


def aggregate(summaries: list[dict]) -> dict:
    raise NotImplementedError


def parse_metrics(text: str) -> list[str]:
    raise NotImplementedError


def format_table(rows: list[dict]) -> str:
    raise NotImplementedError


def should_warn(summary: dict) -> bool:
    raise NotImplementedError
'''
    skeleton = module_doc + base + "".join(blocks) + funcs
    bodies["create_monitors"] = (
        "monitors = [LossMonitor(), GradientMonitor()]\n"
        'for metric in config.get("metrics") or DEFAULT_METRICS:\n'
        "    monitors.append(MetricMonitor(str(metric)))\n"
        'monitors.append(EarlyStoppingMonitor(int(config.get("patience", 3))))\n'
        "return monitors"
    )
    bodies["aggregate"] = (
        "totals: dict[str, float] = {}\n"
        "counts: dict[str, int] = {}\n"
        "for summary in summaries:\n"
        "    for key, value in summary.items():\n"
        "        if isinstance(value, bool):\n"
        "            continue\n"
        "        if isinstance(value, (int, float)):\n"
        "            totals[key] = totals.get(key, 0.0) + float(value)\n"
        "            counts[key] = counts.get(key, 0) + 1\n"
        "return {key: totals[key] / counts[key] for key in totals}"
    )
    bodies["parse_metrics"] = (
        "parts: list[str] = []\n"
        'for chunk in str(text).replace(",", " ").split():\n'
        "    token = chunk.strip().lower()\n"
        "    if token and token not in parts:\n"
        "        parts.append(token)\n"
        "return parts"
    )
    bodies["format_table"] = (
        'header = ("name", "count", "mean", "min", "max", "last")\n'
        'lines = ["  ".join(header)]\n'
        "for row in rows:\n"
        '    lines.append("  ".join(str(row.get(key, "")) for key in header))\n'
        'return "\\n".join(lines)'
    )
    bodies["should_warn"] = (
        'count = int(summary.get("count", 0) or 0)\n'
        'mean = float(summary.get("mean", 0.0) or 0.0)\n'
        "return count > 0 and mean <= 0.0"
    )
    body_lines = {
        name: [(" " * (8 if "." in name else 4)) + line if line else ""
               for line in body.splitlines()]
        for name, body in bodies.items()
    }
    whole = assemble(skeleton, body_lines)
    # Offline-only padding: the scripted client has no model, so the whole
    # reply is inflated past the 4096-token cap to exercise truncation and
    # continuation.  It never reaches the skeleton (unit-level) or real runs.
    appendix = "\n".join(
        f"# NOTE {index}: dashboard compatibility shim "
        f"({index * 37 % 97}-{index * 13 % 89}); no runtime effect."
        for index in range(1, 501)
    )
    whole = whole.rstrip("\n") + "\n\n# ---\n" + appendix + "\n"
    return whole, skeleton, bodies


# ---------------------------------------------------------------- reporting

def summarize(results: list[RunResult]) -> dict:
    grouped: dict[str, list[RunResult]] = {}
    for result in results:
        grouped.setdefault(result.arm, []).append(result)
    out = {}
    for arm, rows in grouped.items():
        out[arm] = {
            "reps": len(rows),
            "pass_rate": round(
                sum(1 for row in rows if row.ast_ok and row.contract_ok
                    and row.smoke_ok and not row.signature_drift) / len(rows), 3,
            ),
            "smoke_rate": round(
                sum(1 for row in rows if row.smoke_ok) / len(rows), 3,
            ),
            "truncations": sum(row.truncations for row in rows),
            "calls_mean": round(statistics.mean(row.calls for row in rows), 2),
            "completion_tokens_mean": round(
                statistics.mean(row.completion_tokens for row in rows), 1,
            ),
            "wall_s_mean": round(
                statistics.mean(row.wall_s for row in rows), 2,
            ),
            "chars_mean": round(
                statistics.mean(row.chars for row in rows), 1,
            ),
        }
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", nargs="+",
                        default=["whole_cont", "whole32", "skeleton"])
    parser.add_argument("--reps", type=int, default=1)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--model", default="deepseek/deepseek-chat-v3.1")
    parser.add_argument("--api-key-env", default="OPENROUTER_API_KEY")
    parser.add_argument("--base-url", default="https://openrouter.ai/api/v1")
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    parser.add_argument("--raw-dir", default="",
                        help="save every raw model reply to this directory")
    args = parser.parse_args()

    whole, skeleton, bodies = offline_fixture()
    results: list[RunResult] = []
    for rep in range(args.reps):
        for arm in args.arm:
            if args.offline:
                client = ScriptedClient(whole, skeleton, bodies, 10 ** 9)
            else:
                api_key = os.environ.get(args.api_key_env, "")
                if not api_key:
                    print(f"missing {args.api_key_env}", file=sys.stderr)
                    return 2
                client = OpenRouterClient(
                    args.model, api_key, args.base_url,
                    Path(args.raw_dir) if args.raw_dir else None, label=arm,
                )
            if arm == "whole_cont":
                result = run_whole_cont(client, rep)
            elif arm == "whole32":
                result = run_whole(4096, 32768, client, arm, rep)
            else:
                result = run_skeleton(client, rep)
            results.append(result)
            print(json.dumps(result.as_dict(), ensure_ascii=False))

    report = {
        "model": "scripted" if args.offline else args.model,
        "offline": args.offline,
        "reps": args.reps,
        "contract": {
            "classes": CONTRACT_CLASSES,
            "functions": CONTRACT_FUNCS,
        },
        "runs": [result.as_dict() for result in results],
        "summary": summarize(results),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    path = Path(args.report)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    print(f"report: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
