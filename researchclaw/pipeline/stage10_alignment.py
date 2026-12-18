"""Stage 10 alignment checks (P-249 / W3).

The alignment judge used to be a single boolean produced by the generator
model from truncated input.  This module splits the decision into three
parts:

* A1 ``hard_checks`` — deterministic structural facts (topic terms, blueprint
  symbols, condition count, probe contract calls);
* A2 ``collect_evidence`` — structural evidence that includes the bodies of
  the data/train/monitor hooks, not just signatures;
* A3 ``judge`` — a rubric-based reviewer verdict with ``unknown`` as a
  first-class outcome.

Until E1 calibration passes, callers run in ``warn`` mode: a misaligned or
unknown verdict is recorded but never blocks the stage.
"""

from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Mapping

import yaml

from researchclaw.pipeline._helpers import (
    _extract_topic_keywords,
    _safe_json_loads,
)
from researchclaw.pipeline.codegen_evidence import declared_symbols
from researchclaw.pipeline.integration_probe import monitor_contract_status

RUBRIC_VERSION = "alignment-rubric-v1"

DATA_NAMES = ("get_dataset", "load_dataset", "make_dataset", "build_dataset")
TRAIN_NAMES = ("train_model", "fit_model", "train")
MONITOR_HOOKS = ("fit_calibration", "score")
MONITOR_ALT = ("evaluate_monitor",)
CORE_NAMES = DATA_NAMES + TRAIN_NAMES + MONITOR_HOOKS + MONITOR_ALT


def _declared_monitor_names(blueprint: Any) -> list[str]:
    """P-391 (S-2): concrete monitor classes declared by the blueprint."""
    names: list[str] = []
    files = blueprint.get("files") if isinstance(blueprint, dict) else None
    if not isinstance(files, list):
        return names
    for entry in files:
        if not isinstance(entry, dict):
            continue
        classes = entry.get("classes")
        if isinstance(classes, list):
            for cls in classes:
                if not isinstance(cls, dict):
                    continue
                name = str(cls.get("name") or "")
                if name.endswith("Monitor") and not name.startswith("Base"):
                    if name not in names:
                        names.append(name)
        symbols = entry.get("symbols")
        if isinstance(symbols, list):
            for sym in symbols:
                name = str(sym)
                if (
                    name.endswith("Monitor")
                    and not name.startswith("Base")
                    and name not in names
                ):
                    names.append(name)
    return names


MAX_MAIN_CHARS = 12000
MAX_EVIDENCE_CHARS = 24000
MAX_ANCHORS = 8


@dataclass(frozen=True)
class AlignmentReport:
    verdict: str  # aligned / misaligned / unknown
    hard_failures: list[dict] = field(default_factory=list)
    anchors: list[str] = field(default_factory=list)
    judge: dict = field(default_factory=dict)
    independent: bool = False
    rubric_version: str = RUBRIC_VERSION
    evidence_digest: str = ""

    def to_dict(self) -> dict:
        return {
            "verdict": self.verdict,
            "hard_failures": list(self.hard_failures),
            "anchors": list(self.anchors),
            "judge": dict(self.judge),
            "independent": self.independent,
            "rubric_version": self.rubric_version,
            "evidence_digest": self.evidence_digest,
        }


def digest_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()


def _defined_names(code: str) -> set[str]:
    try:
        tree = ast.parse(str(code or ""))
    except SyntaxError:
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
    return names


def _import_names(code: str) -> set[str]:
    try:
        tree = ast.parse(str(code or ""))
    except SyntaxError:
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split(".")[0])
                names.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                names.add(node.module.split(".")[0])
            for alias in node.names:
                names.add(alias.asname or alias.name)
    return names


def _blueprint_files(blueprint: Mapping[str, Any] | None) -> dict[str, list[str]]:
    """Map ``basename -> declared symbols`` from the blueprint."""
    if not isinstance(blueprint, Mapping):
        return {}
    entries = blueprint.get("files")
    if isinstance(entries, dict):
        entries = [
            {**entry, "name": entry.get("name") or key}
            if isinstance(entry, dict) else {"name": str(key)}
            for key, entry in entries.items()
        ]
    if not isinstance(entries, list):
        return {}
    out: dict[str, list[str]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name") or entry.get("path") or entry.get("filename")
        if not name:
            continue
        basename = str(name).replace("\\", "/").rsplit("/", 1)[-1]
        symbols = declared_symbols(blueprint, basename)
        if symbols:
            out[basename] = symbols
    return out


def _plan_conditions(exp_plan: str) -> list[str]:
    """Best-effort condition names from the experiment plan YAML."""
    try:
        data = yaml.safe_load(str(exp_plan or ""))
    except (yaml.YAMLError, ValueError):
        return []
    if not isinstance(data, (dict, list)):
        return []
    found: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if str(key).lower() == "conditions":
                    if isinstance(value, dict):
                        found.extend(str(k) for k in value)
                    elif isinstance(value, list):
                        for item in value:
                            if isinstance(item, dict):
                                name = item.get("name") or item.get("id")
                                if name:
                                    found.append(str(name))
                            elif isinstance(item, str):
                                found.append(item)
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    return sorted({name for name in found if name})


_CONDITION_RE = re.compile(
    r"""condition\s*=\s*["']([^"']+)["']|["']condition["']\s*:\s*["']([^"']+)["']"""
)


def _code_conditions(files: Mapping[str, str]) -> list[str]:
    names: set[str] = set()
    for code in files.values():
        for match in _CONDITION_RE.finditer(str(code or "")):
            value = match.group(1) or match.group(2)
            if value:
                names.add(value)
    return sorted(names)


def _contains_name(files: Mapping[str, str], name: str) -> bool:
    pattern = re.compile(r"\b" + re.escape(name) + r"\b")
    return any(pattern.search(str(code or "")) for code in files.values())


def hard_checks(
    topic: str,
    files: Mapping[str, str],
    blueprint: Mapping[str, Any] | None,
    exp_plan: str = "",
) -> list[dict]:
    """A1 deterministic checks; an empty list means structurally plausible."""
    failures: list[dict] = []
    files = files or {}

    # 1) Topic technical terms must appear somewhere in code/identifiers.
    terms = _extract_topic_keywords(str(topic or ""))
    if terms:
        haystack = " ".join(
            [str(name).lower() for name in files]
            + [" ".join(sorted(_defined_names(code))) for code in files.values()]
            + [" ".join(sorted(_import_names(code))) for code in files.values()]
            + [str(code).lower() for code in files.values()]
        )
        if not any(term.lower() in haystack for term in terms):
            failures.append({
                "code": "topic_terms_missing",
                "detail": "none of the topic terms appears in code/identifiers: "
                + ", ".join(terms[:8]),
            })

    # 2) Every blueprint-declared symbol must be defined by its file.
    for file_name, symbols in sorted(_blueprint_files(blueprint).items()):
        code = files.get(file_name, "")
        if not code:
            code = next(
                (
                    text for name, text in files.items()
                    if str(name).replace("\\", "/").rsplit("/", 1)[-1] == file_name
                ),
                "",
            )
        defined = _defined_names(code)
        missing = [symbol for symbol in symbols if symbol not in defined]
        if missing:
            failures.append({
                "code": "blueprint_symbol_missing",
                "detail": f"{file_name}: " + ", ".join(sorted(missing)),
            })

    # 3) A plan with multiple conditions must be visible in the code.
    plan_conditions = _plan_conditions(exp_plan)
    if len(plan_conditions) >= 2:
        code_conditions = _code_conditions(files)
        if len(code_conditions) < 2:
            failures.append({
                "code": "condition_count_low",
                "detail": (
                    f"plan declares {len(plan_conditions)} conditions; "
                    f"code exposes {len(code_conditions)}"
                ),
            })

    # 4) Probe contract calls.
    if not any(_contains_name(files, name) for name in DATA_NAMES):
        failures.append({
            "code": "core_data_missing",
            "detail": "no data entry (" + "/".join(DATA_NAMES) + ")",
        })
    if not any(_contains_name(files, name) for name in TRAIN_NAMES):
        failures.append({
            "code": "core_train_missing",
            "detail": "no training entry (" + "/".join(TRAIN_NAMES) + ")",
        })
    monitor_expected = (
        "monitor" in str(topic or "").lower()
        or "monitor" in " ".join(files).lower()
        or "monitor" in str(blueprint or "").lower()
        or "monitor" in " ".join(str(code) for code in files.values()).lower()
    )
    if monitor_expected:
        # P-391 (S-2): align with the probe contract (score + fit/fit_calibration
        # may be inherited).  When the blueprint declares concrete monitor
        # classes they are checked individually, so a legacy
        # ``evaluate_monitor`` helper cannot mask a declared class that lacks
        # hooks.  With no declared classes the legacy ``evaluate_monitor``
        # alternative is kept for the P-254 calibration fixtures.
        expected_monitors = _declared_monitor_names(blueprint)
        statuses = monitor_contract_status(
            {str(k): str(v) for k, v in (files or {}).items()},
            expected_monitors or None,
        )
        unmet = [item for item in statuses if item.get("reason") != "ok"]
        has_alt = any(_contains_name(files, name) for name in MONITOR_ALT)
        if expected_monitors:
            missing = bool(unmet)
        else:
            missing = (not statuses or bool(unmet)) and not has_alt
        if missing:
            if unmet:
                detail = "monitor expected but contract unmet: " + ", ".join(
                    f"{item['name']}({item['reason']})" for item in unmet[:6]
                )
            else:
                detail = (
                    "monitor expected but no fit_calibration/score or "
                    "evaluate_monitor found"
                )
            failures.append({
                "code": "core_monitor_missing",
                "detail": detail,
            })

    return failures


def _function_source(code: str, wanted: set[str]) -> list[str]:
    try:
        tree = ast.parse(str(code or ""))
    except SyntaxError:
        return []
    chunks: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name not in wanted:
            continue
        segment = ast.get_source_segment(str(code), node)
        if segment:
            chunks.append(segment)
    return chunks


def collect_evidence(
    files: Mapping[str, str],
    blueprint: Mapping[str, Any] | None = None,
) -> str:
    """A2 structural evidence: inventory + main body + core hook bodies."""
    files = files or {}
    inventory = "\n".join(
        f"  {name}: {str(code).count(chr(10)) + 1} lines, {len(str(code))} chars"
        for name, code in files.items()
    )
    main_name = "main.py" if "main.py" in files else next(iter(files), "")
    main_code = str(files.get(main_name, ""))
    if len(main_code) > MAX_MAIN_CHARS:
        main_code = main_code[:MAX_MAIN_CHARS] + "\n... [main truncated]"

    core_chunks: list[str] = []
    signature_chunks: list[str] = []
    wanted = set(CORE_NAMES)
    for name, code in files.items():
        if name == main_name:
            continue
        for chunk in _function_source(code, wanted):
            core_chunks.append(f"# --- {name} (core hook body) ---\n{chunk}")
        sig_lines = [
            line for line in str(code).splitlines()
            if line.strip().startswith((
                "def ", "class ", "async def ", "import ", "from ",
            ))
        ]
        if sig_lines:
            signature_chunks.append(
                f"# --- {name} (imports + signatures) ---\n"
                + "\n".join(sig_lines)
            )

    text = (
        f"FILES GENERATED:\n{inventory}\n\n"
        f"# --- {main_name} (FULL entry point) ---\n{main_code}\n\n"
        + "\n\n".join(core_chunks)
        + "\n\n"
        + "\n\n".join(signature_chunks)
    )
    if len(text) > MAX_EVIDENCE_CHARS:
        text = text[:MAX_EVIDENCE_CHARS] + "\n... [evidence truncated]"
    return text


JUDGE_SYSTEM = (
    "You are an independent scientific code reviewer checking whether the "
    "experiment code tests the stated research topic. You must return strict "
    "JSON only. Use verdict 'unknown' ONLY when the evidence is genuinely "
    "insufficient to make any determination; do not use 'unknown' for "
    "borderline cases. When in doubt between 'aligned' and 'misaligned', "
    "choose the better-supported verdict rather than 'unknown'. Do not guess."
)

JUDGE_PROMPT = """Research topic: {topic}

Experiment evidence:
```python
{evidence}
```

Evaluate four dimensions, each 1 (absent) to 5 (explicit):
- topic: does the code implement the constructs named in the topic?
- data: is there a real dataset pipeline matching the topic?
- conditions: are the experimental conditions meaningfully different?
- evaluation: is there a metric/monitor that measures the claimed effect?

Return strict JSON:
{{"verdict": "aligned|misaligned|unknown",
  "scores": {{"topic": 1-5, "data": 1-5, "conditions": 1-5, "evaluation": 1-5}},
  "anchors": ["short evidence references"],
  "reason": "one or two sentences"}}

Rules:
- 'misaligned' requires a concrete anchor (missing method, wrong data, identical conditions).
- 'unknown' is ONLY for genuinely insufficient evidence (e.g., code is entirely missing, evidence is entirely truncated). Do not use 'unknown' for borderline cases or when you can make a reasonable judgment.
- Do not mark misaligned merely because helper files show signatures only.
"""


def _normalize_anchors(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    anchors: list[str] = []
    for item in value:
        text = str(item).strip()
        if text:
            anchors.append(text[:300])
        if len(anchors) >= MAX_ANCHORS:
            break
    return anchors


def judge(
    topic: str,
    evidence: str,
    reviewer_llm: Any,
    *,
    rubric_version: str = RUBRIC_VERSION,
) -> dict:
    """A3 rubric judge; parse failures and missing clients become ``unknown``."""
    if reviewer_llm is None:
        return {
            "verdict": "unknown",
            "scores": {},
            "anchors": [],
            "reason": "no reviewer client available",
            "rubric_version": rubric_version,
            "parse_ok": False,
        }
    prompt = JUDGE_PROMPT.format(topic=topic, evidence=evidence)
    try:
        response = reviewer_llm.chat(
            [{"role": "user", "content": prompt}],
            system=JUDGE_SYSTEM,
            max_tokens=1024,
        )
        content = getattr(response, "content", "")
    except Exception as exc:  # noqa: BLE001 - judge never blocks on transport
        return {
            "verdict": "unknown",
            "scores": {},
            "anchors": [],
            "reason": f"judge call failed: {type(exc).__name__}",
            "rubric_version": rubric_version,
            "parse_ok": False,
        }
    data = _safe_json_loads(content, {})
    if not isinstance(data, dict) or not data:
        return {
            "verdict": "unknown",
            "scores": {},
            "anchors": [],
            "reason": "judge returned non-JSON",
            "rubric_version": rubric_version,
            "parse_ok": False,
        }
    verdict = str(data.get("verdict", "")).strip().lower()
    if verdict not in ("aligned", "misaligned", "unknown"):
        verdict = "unknown"
    scores = data.get("scores") if isinstance(data.get("scores"), dict) else {}
    return {
        "verdict": verdict,
        "scores": scores,
        "anchors": _normalize_anchors(data.get("anchors")),
        "reason": str(data.get("reason", ""))[:500],
        "suggestions": str(data.get("suggestions", ""))[:500],
        "rubric_version": rubric_version,
        "parse_ok": True,
    }


def decide(report: AlignmentReport, *, mode: str = "warn") -> str:
    """Fold A1 + A3 into one verdict.

    The verdict is folded from evidence only: A1 hard failures and the A3
    judge verdict decide the outcome; ``unknown`` is never upgraded.  ``mode``
    is advisory metadata for callers (the gate block in Stage 10 decides
    whether a ``misaligned`` verdict blocks).
    """
    if report.hard_failures:
        return "misaligned"
    if report.verdict in ("aligned", "misaligned"):
        return report.verdict
    return "unknown"


def build_report(
    topic: str,
    files: Mapping[str, str],
    blueprint: Mapping[str, Any] | None,
    exp_plan: str,
    reviewer_llm: Any,
    *,
    independent: bool = False,
    mode: str = "warn",
) -> AlignmentReport:
    """Run A1 → A2 → A3 and return one report."""
    failures = hard_checks(topic, files, blueprint, exp_plan)
    evidence = collect_evidence(files, blueprint)
    judge_result: dict = {}
    if not failures:
        judge_result = judge(topic, evidence, reviewer_llm)
    verdict = "misaligned" if failures else str(
        judge_result.get("verdict", "unknown")
    )
    report = AlignmentReport(
        verdict=verdict,
        hard_failures=failures,
        anchors=_normalize_anchors(judge_result.get("anchors")),
        judge=judge_result,
        independent=bool(independent),
        evidence_digest=digest_text(evidence),
    )
    # ``decide`` is the single place that folds A1/A3; keep it authoritative.
    final = decide(report, mode=mode)
    if final != report.verdict:
        report = AlignmentReport(
            verdict=final,
            hard_failures=report.hard_failures,
            anchors=report.anchors,
            judge=report.judge,
            independent=report.independent,
            rubric_version=report.rubric_version,
            evidence_digest=report.evidence_digest,
        )
    return report
