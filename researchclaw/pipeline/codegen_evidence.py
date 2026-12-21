"""Stage 10 evidence gates: blueprint vs. delivered artifacts (B-32 M2).

M1 made an existing blueprint parse; M2 makes Stage 10 answer the next
question: *did the code we are about to ship actually implement it?*  The
field failure was a blueprint declaring five files, six monitor classes and
an AUROC metric, while Stage 10 delivered ``config.py`` plus a config
self-check ``main.py`` and still reported DONE.

The gates here are deliberately read-only and side-effect free apart from
writing ``stage-10/codegen_evidence.json``.  They never repair artefacts:
a failing gate means the stage must fail, not that we should guess.
"""

from __future__ import annotations

import ast
import io
import json
import logging
import re
import tokenize
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from researchclaw.pipeline.metric_contract import (
    is_placeholder_metric,
    normalize_metric,
    validate_metrics,
)
from researchclaw.pipeline.contract_registry import (
    CANONICAL_DATA_ENTRY_NAME as _CANONICAL_DATA_ENTRY_NAME,
    CONFIG_PARAM_NAMES as _CONFIG_PARAM_NAMES,
    DATASET_PARAM_NAMES as _DATASET_PARAM_NAMES,
    TRAIN_ENTRY_NAMES as _TRAIN_ENTRY_NAMES,
    build_contract_registry,
    declaration_mentions_loader as _declaration_mentions_loader,
    is_data_entry_name as _is_data_entry_name,
    param_role as _param_role,
    parse_signature,
)
from researchclaw.pipeline.entrypoint_contract import entrypoint_issues
from researchclaw.utils.paths import safe_join

logger = logging.getLogger(__name__)

EVIDENCE_NAME = "codegen_evidence.json"
BLUEPRINT_NAME = "architecture_spec.yaml"

_METRIC_DEF_MARK = "METRIC_DEF:"
# B-34 (F-3): stop only at the format separators (whitespace, ``|``, ``;``).
# The previous class also excluded ``)`` and ``]``, so names such as
# ``auroc(delta)`` and ``hit@k[5]`` were cut in half and failed the gate.
# P-343: metric names contain spaces ("Change-point detection F1 score").
# The old `[^\s|;]+` stopped at the first space and truncated every multi-word
# name to its first token, so a correct entrypoint was rejected.  Stop at the
# field separator / line end instead, never at whitespace.
_METRIC_DEF_RE = re.compile(r"METRIC_DEF:\s*([^|\n;]+)")
_METRIC_KEYS = ("primary_metric", "metric", "metric_name")
_DATA_SOURCE_KEYS = ("data_source", "dataset_source")

# P-396 (S-2): reject late rewrites that introduce ``config.<attr>`` reads
# missing from the statically enumerable config class.  False restores the
# pre-P-396 behaviour (no extra analysis, no extra rejection/trace).
CONFIG_CONTRACT_GUARD_ENABLED = True
_CONFIG_MODULE_STEMS = frozenset({"config", "configs", "settings", "configuration"})
_CONFIG_ALIASES = frozenset({"config", "cfg", "settings", "conf", "configuration"})


@dataclass
class _ConfigSchema:
    found: bool = False
    class_name: str = ""
    fields: frozenset[str] = frozenset()
    dynamic: bool = False
_SOURCE_KEYS = ("source", "sources", "provider")
_FILE_NAME_KEYS = ("name", "path", "filename", "file")
_CONFIG_SUFFIXES = ("Config", "Settings", "Params")
_NON_COMPUTE_NAMES = {"main", "cli", "parse_args", "get_config", "load_config"}
_NON_COMPUTE_PREFIXES = ("check_", "validate_", "test_", "assert_")
# A continuation line such as ``nested: value`` (or ``key:``) means the item
# is a mapping, not prose (P-202 F-3).
_MAPPING_LINE_RE = re.compile(r"^[^\s:#][^:]*:(?:\s|$)")
_MAX_SOURCE_DEPTH = 4


@dataclass(frozen=True)
class EvidenceFailure:
    """One blocking reason why Stage 10 must not report DONE."""

    code: str
    detail: str

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "detail": self.detail}


@dataclass
class EvidenceReport:
    failures: list[EvidenceFailure] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    synthetic_data: bool = False

    @property
    def ok(self) -> bool:
        return not self.failures

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "failures": [f.as_dict() for f in self.failures],
            "warnings": list(self.warnings),
            "synthetic_data": self.synthetic_data,
            "at": datetime.now(timezone.utc).isoformat(),
        }


# ---------------------------------------------------------------------------
# Blueprint parsing
# ---------------------------------------------------------------------------


def load_blueprint(stage_dir: Path) -> dict[str, Any] | None:
    """Load the blueprint, preferring YAML and falling back to JSON.

    P-230 (B-1): the generator now also writes ``architecture_spec.json``
    from the parsed dict, so a YAML quoting accident cannot blind the gates.
    """
    yaml_path = stage_dir / BLUEPRINT_NAME
    if yaml_path.is_file():
        try:
            import yaml

            data = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:  # noqa: BLE001 - try the JSON twin below
            pass
    json_path = stage_dir / "architecture_spec.json"
    if json_path.is_file():
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - unreadable means unavailable
            return None
        return data if isinstance(data, dict) else None
    return None


def _as_text(value: Any) -> str:
    return str(value).strip() if isinstance(value, (str, int, float)) else ""


def _find_metric(node: Any, depth: int = 0) -> str:
    """Recursively look for a metric name in the blueprint (depth ≤ 3)."""
    if depth > 3 or not isinstance(node, dict):
        return ""
    for key in _METRIC_KEYS:
        found = _as_text(node.get(key))
        if found:
            return found
    for value in node.values():
        if isinstance(value, dict):
            found = _find_metric(value, depth + 1)
            if found:
                return found
    return ""


def _collect_sources(
    node: Mapping[str, Any], keys: tuple[str, ...], depth: int = 0,
) -> list[str]:
    """Collect leaf strings under ``keys``.

    P-202 (F-2): containers are walked down to their leaves instead of being
    stringified, so a ``sources: [{provider: x}]`` declaration yields ``"x"``
    rather than ``"{'provider': 'x'}"``.
    """
    found: list[str] = []
    for key in keys:
        found.extend(_leaf_strings(node.get(key), depth))
    return found


def _leaf_strings(value: Any, depth: int = 0) -> list[str]:
    """Leaf strings of a nested YAML/JSON value (depth-capped)."""
    if depth > _MAX_SOURCE_DEPTH:
        return []
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return [str(value)]
    if isinstance(value, dict):
        out: list[str] = []
        for item in value.values():
            out.extend(_leaf_strings(item, depth + 1))
        return out
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            out.extend(_leaf_strings(item, depth + 1))
        return out
    return []


def _find_data_sources(node: Any, depth: int = 0) -> list[str]:
    """Collect declared data sources (``data.source`` / ``data_source``)."""
    if depth > 3 or not isinstance(node, dict):
        return []
    found = _collect_sources(node, _DATA_SOURCE_KEYS, depth)
    for container in ("data", "dataset", "input"):
        child = node.get(container)
        if isinstance(child, dict):
            found.extend(_collect_sources(child, _SOURCE_KEYS, depth + 1))
            found.extend(_find_data_sources(child, depth + 1))
        elif isinstance(child, list):
            for item in child:
                if isinstance(item, dict):
                    found.extend(_collect_sources(item, _SOURCE_KEYS, depth + 1))
                    found.extend(_find_data_sources(item, depth + 1))
    return found


def _declared_files(blueprint: Mapping[str, Any]) -> list[tuple[str, bool]]:
    """Blueprint files that are required, as ``(name, optional)`` tuples.

    Only entries carrying ``generation_order`` participate, matching the
    design's "the gate applies to ordered files only" rule.
    """
    entries = blueprint.get("files")
    if isinstance(entries, dict):
        entries = [
            {**_entry, "name": _entry.get("name") or str(key)}
            if isinstance(_entry, dict) else {"name": str(key)}
            for key, _entry in entries.items()
        ]
    if not isinstance(entries, list):
        return []
    out: list[tuple[str, bool]] = []
    for entry in entries:
        if not isinstance(entry, dict) or "generation_order" not in entry:
            continue
        name = next(
            (_as_text(entry.get(key)) for key in _FILE_NAME_KEYS
             if _as_text(entry.get(key))),
            "",
        )
        if not name:
            continue
        out.append((name, bool(entry.get("optional"))))
    return out


def _basename(name: str) -> str:
    return name.replace("\\", "/").rsplit("/", 1)[-1].strip()


def _declared_symbols(
    blueprint: Mapping[str, Any],
) -> list[tuple[str, str]]:
    """Blueprint-declared ``(file, symbol)`` pairs (B-34 M4).

    P-284: derived from :mod:`contract_registry`; only ordered files
    participate, matching ``_declared_files``.  ``symbols``/``required_symbols``
    accept plain strings or ``{name: ...}`` mappings; ``classes``/``functions``
    accept strings or ``{name: ...}`` too, so all four spellings work.
    """
    return [
        (file_name, symbol)
        for file_name, symbol in build_contract_registry(
            blueprint,
        ).declared_symbol_pairs(ordered_only=True)
    ]


# P-284: the symbol/signature contract now comes from the single registry in
# ``contract_registry``; the helpers below are thin adapters kept for the
# existing call sites and tests.
def _signature_spec(signature: str) -> tuple[list[str], int, bool] | None:
    """Parse ``(config, dataset=..., *args) -> T`` into a small contract."""
    contract = parse_signature(signature)
    if contract is None:
        return None
    return list(contract.positional), contract.required, contract.wildcard


def _declared_signatures(
    blueprint: Mapping[str, Any],
) -> list[tuple[str, str, str]]:
    """Blueprint-declared ``(file, function, signature)`` triples."""
    return list(build_contract_registry(blueprint).declared_signature_triples())


def _actual_signature(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
) -> tuple[list[str], int, bool, bool]:
    args = node.args
    positional = [arg.arg for arg in list(args.posonlyargs) + list(args.args)]
    required = max(0, len(positional) - len(args.defaults))
    return positional, required, args.vararg is not None, args.kwarg is not None


def _format_signature(names: list[str], varargs: bool, kwarg: bool) -> str:
    parts = list(names)
    if varargs:
        parts.append("*args")
    if kwarg:
        parts.append("**kwargs")
    return "(" + ", ".join(parts) + ")"


def signature_mismatches(
    blueprint: Mapping[str, Any], file_name: str, code: str,
) -> list[str]:
    """Declared signatures that the delivered module does not satisfy.

    Arity is always checked.  For training/data entries the first two
    parameters additionally have to look like ``config`` and ``dataset``;
    aliases such as ``cfg``/``ds`` are accepted.  Returns human-readable
    issues (without the file prefix).
    """
    wanted = [
        (name, signature)
        for declared_file, name, signature in _declared_signatures(blueprint)
        if declared_file == _basename(file_name)
    ]
    if not wanted or not str(code or "").strip():
        return []
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    defined = {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    issues: list[str] = []
    for func_name, signature in wanted:
        node = defined.get(func_name)
        if node is None:
            continue
        spec = _signature_spec(signature)
        if spec is None or spec[2]:
            continue
        expected_names, expected_required, _ = spec
        actual_names, actual_required, varargs, kwarg = _actual_signature(node)
        problem = ""
        if actual_required > len(expected_names):
            problem = (
                f"requires {actual_required} parameter(s), blueprint "
                f"declares {len(expected_names)}"
            )
        elif not varargs and not kwarg and len(actual_names) < expected_required:
            problem = (
                f"accepts {len(actual_names)} positional parameter(s), "
                f"blueprint declares {expected_required}"
            )
        elif func_name in _TRAIN_ENTRY_NAMES or _is_data_entry_name(func_name):
            if expected_names and _param_role(expected_names[0]) == "config":
                if actual_names:
                    if actual_names[0].lower() not in _CONFIG_PARAM_NAMES:
                        problem = (
                            f"first parameter is {actual_names[0]!r}, expected "
                            "a config parameter"
                        )
                elif not (kwarg or varargs):
                    problem = "no config parameter"
            if not problem and len(expected_names) > 1:
                if _param_role(expected_names[1]) == "dataset":
                    if len(actual_names) >= 2:
                        if actual_names[1].lower() not in _DATASET_PARAM_NAMES:
                            problem = (
                                f"second parameter is {actual_names[1]!r}, "
                                "expected a dataset parameter"
                            )
                    elif not (kwarg or varargs):
                        problem = "no dataset parameter"
        if problem:
            actual = _format_signature(actual_names, varargs, kwarg)
            issues.append(
                f"{func_name} signature {actual} does not match blueprint "
                f"{signature}: {problem}"
            )
    return issues


def check_entrypoint_calls(
    blueprint: Mapping[str, Any], files: Mapping[str, str],
) -> list[EvidenceFailure]:
    """Validate ``main.py`` call arity for declared train/data entries."""
    main_code = files.get("main.py")
    if not main_code:
        return []
    targets: dict[str, tuple[list[str], int, bool]] = {}
    for _file_name, name, signature in _declared_signatures(blueprint):
        if name not in _TRAIN_ENTRY_NAMES and not _is_data_entry_name(name):
            continue
        spec = _signature_spec(signature)
        if spec is not None:
            targets[name] = spec
    if not targets:
        return []
    try:
        tree = ast.parse(str(main_code))
    except SyntaxError:
        return []
    failures: list[EvidenceFailure] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        spec = targets.get(node.func.id)
        if spec is None:
            continue
        names, required, wildcard = spec
        if wildcard:
            continue
        if any(isinstance(arg, ast.Starred) for arg in node.args):
            continue
        if any(keyword.arg is None for keyword in node.keywords):
            continue
        positional = len(node.args)
        if positional > len(names):
            failures.append(EvidenceFailure(
                code="entrypoint_call_mismatch",
                detail=(
                    f"main.py:{node.func.id} call passes {positional} "
                    f"positional argument(s); blueprint declares {names}"
                ),
            ))
            continue
        covered = set(names[:positional]) | {
            str(keyword.arg) for keyword in node.keywords if keyword.arg
        }
        missing = [name for name in names[:required] if name not in covered]
        if missing:
            failures.append(EvidenceFailure(
                code="entrypoint_call_mismatch",
                detail=(
                    f"main.py:{node.func.id} call misses {missing}; "
                    f"blueprint declares {names}"
                ),
            ))
    return failures


def file_contract_violations(
    blueprint: Mapping[str, Any], file_name: str, code: str,
) -> list[str]:
    """Missing symbols + signature issues for one delivered file."""
    issues = [
        f"missing symbol {symbol}"
        for symbol in missing_symbols(blueprint, file_name, code)
    ]
    issues.extend(signature_mismatches(blueprint, file_name, code))
    if _basename(file_name) == "main.py":
        issues.extend(
            failure.detail
            for failure in check_entrypoint_calls(
                blueprint, {_basename(file_name): code},
            )
        )
    return issues


_DATA_FILE_STEMS = frozenset({
    "data", "dataset", "datasets", "feature", "features",
    "pipeline", "data_pipeline",
})
_DATA_PURPOSE_HINTS = ("data", "dataset", "preprocess", "feature")
# P-393 (S-2): rollback switch for canonical data entry detection.  False
# restores the P-261 name-only whitelist check.
DATA_ENTRY_CANONICAL_GUARD_ENABLED = True


def _data_entry_declarations(
    blueprint: Mapping[str, Any],
) -> list[Any]:
    """Declarations whose names look like a data entry (P-393 S-2)."""
    out: list[Any] = []
    for entry in _blueprint_file_entries(blueprint):
        for key in ("functions", "symbols", "required_symbols", "classes"):
            items = entry.get(key)
            if not isinstance(items, (list, tuple)):
                continue
            for item in items:
                if isinstance(item, Mapping):
                    name = str(item.get("name") or "")
                else:
                    name = str(item or "")
                if _is_data_entry_name(name):
                    out.append(item)
    return out


def ensure_data_entry_contract(blueprint: dict[str, Any]) -> bool:
    """Inject ``get_dataset(config)`` when the blueprint omits a data entry.

    The integration probe only accepts module-level ``get_*/load_*/make_*/build_*``
    names ending in ``dataset``.  Planning models sometimes describe data
    loading as a class method (``FinancialRegimeDataset.build``) or a
    ``get_dataloaders`` helper, which generates perfectly readable code that the
    probe cannot call.  Injecting the contract into the parsed blueprint makes
    the existing symbol gate require the entry at module-generation time,
    instead of failing the whole stage at the probe after hours of work.

    Returns ``True`` when a contract was injected.
    """
    entries = blueprint.get("files")
    if isinstance(entries, dict):
        entries = [
            {**entry, "name": entry.get("name") or str(key)}
            if isinstance(entry, dict) else {"name": str(key)}
            for key, entry in entries.items()
        ]
    if not isinstance(entries, list):
        return False
    files = [
        entry for entry in entries
        if isinstance(entry, dict) and entry.get("name")
    ]
    if not files:
        return False

    declared_pairs = _declared_symbols(blueprint)
    if any(
        symbol == _CANONICAL_DATA_ENTRY_NAME
        for _, symbol in declared_pairs
    ):
        return False
    data_declarations = _data_entry_declarations(blueprint)
    if data_declarations:
        if not DATA_ENTRY_CANONICAL_GUARD_ENABLED:
            if any(_is_data_entry_name(symbol) for _, symbol in declared_pairs):
                return False
        elif not any(
            _declaration_mentions_loader(item) for item in data_declarations
        ):
            return False
        # P-393 (S-2): an explicit DataLoader mapping declaration (e.g.
        # load_dataset(cfg) -> dict[str, DataLoader]) does not satisfy the
        # probe dataset contract; fall through and inject canonical get_dataset.

    def _stem(entry: Mapping[str, Any]) -> str:
        return _basename(str(entry.get("name") or "")).rsplit(".", 1)[0].lower()

    preferred = [entry for entry in files if _stem(entry) in _DATA_FILE_STEMS]
    if not preferred:
        preferred = [
            entry for entry in files
            if any(
                hint in str(entry.get("purpose") or "").lower()
                for hint in _DATA_PURPOSE_HINTS
            )
        ]
    if not preferred:
        # No identifiable data module: do not scatter the contract into an
        # unrelated file (a pure model module would then be forced to define a
        # dataset it never uses).  The probe still fails honestly, and the
        # planning prompt asks for a dedicated data module.
        return False

    target = preferred[0]
    functions = target.get("functions")
    if not isinstance(functions, list):
        functions = []
        target["functions"] = functions
    functions.append({
        "name": "get_dataset",
        "signature": "(config) -> dict",
        "pseudocode": (
            "1. Build or load the dataset from config; use a deterministic "
            "synthetic fallback when external data is unavailable. Only use "
            "fields declared in config.py — never speculative fields such as "
            "`config.data.input_dim`.\n"
            "2. Return a mapping with 'X' (2-D array, shape [T, F]) and "
            "'y_next' (length T); T must satisfy the probe minimum.\n"
            "3. Optionally include 'cal_mask' and 'test_mask' (bool arrays of "
            "length T).\n"
            "4. Never return None and do not only expose data loading as a "
            "class method."
        ),
    })
    return True


_TRAIN_FILE_STEMS = frozenset({
    "train", "training", "trainer", "models", "model", "fit",
})
_TRAIN_PURPOSE_HINTS = ("train", "training", "fit", "optim", "learning")


def _blueprint_file_entries(blueprint: Mapping[str, Any]) -> list[dict[str, Any]]:
    entries = blueprint.get("files")
    if isinstance(entries, dict):
        entries = [
            {**entry, "name": entry.get("name") or str(key)}
            if isinstance(entry, dict) else {"name": str(key)}
            for key, entry in entries.items()
        ]
    if not isinstance(entries, list):
        return []
    return [
        entry for entry in entries
        if isinstance(entry, dict) and entry.get("name")
    ]


def _normalize_train_entry_signatures(files: list[dict[str, Any]]) -> bool:
    """Rewrite an already-declared train entry with a wrong signature.

    P-279: a blueprint can declare ``train_model(model, dataset, config)`` and
    the generator will faithfully implement it, while the probe/entrypoint use
    ``train_model(config, dataset)``.  The declaration, not the generated code,
    is the single contract, so normalize it here before generation.  Entries
    without a signature keep the legacy behaviour (name-only contract).
    """
    changed = False
    for entry in files:
        functions = entry.get("functions")
        items = list(functions) if isinstance(functions, (list, tuple)) else []
        for item in items:
            if not isinstance(item, dict):
                continue
            if _as_text(item.get("name")) not in _TRAIN_ENTRY_NAMES:
                continue
            signature = _as_text(item.get("signature"))
            if not signature:
                continue
            spec = _signature_spec(signature)
            valid = bool(
                spec is not None
                and not spec[2]
                and len(spec[0]) >= 2
                and _param_role(spec[0][0]) == "config"
                and _param_role(spec[0][1]) == "dataset"
            )
            if valid:
                continue
            item["signature"] = "(config, dataset) -> tuple"
            pseudocode = str(item.get("pseudocode") or "")
            note = (
                "Signature contract: train_model(config, dataset) -> "
                "(model, history); do not add required parameters."
            )
            if note not in pseudocode:
                item["pseudocode"] = (
                    pseudocode + ("\n" if pseudocode else "") + note
                )
            changed = True
    return changed


def ensure_train_entry_contract(blueprint: dict[str, Any]) -> bool:
    """Inject ``train_model(config, dataset)`` when the blueprint omits one.

    The integration probe calls the first module-level ``train_model`` /
    ``fit_model`` / ``train`` and requires it to return a model exposing
    ``forward()`` (or ``(model, history)``).  Blueprints that describe training
    only as a class method (``Trainer.fit``) or as internal helpers
    (``train_frozen_model``) generate code the probe cannot call.
    """
    files = _blueprint_file_entries(blueprint)
    if not files:
        return False
    if _normalize_train_entry_signatures(files):
        return True
    if any(
        symbol in _TRAIN_ENTRY_NAMES
        for _, symbol in _declared_symbols(blueprint)
    ):
        return False

    def _stem(entry: Mapping[str, Any]) -> str:
        return _basename(str(entry.get("name") or "")).rsplit(".", 1)[0].lower()

    preferred = [entry for entry in files if _stem(entry) in _TRAIN_FILE_STEMS]
    if not preferred:
        preferred = [
            entry for entry in files
            if any(
                hint in str(entry.get("purpose") or "").lower()
                for hint in _TRAIN_PURPOSE_HINTS
            )
        ]
    if not preferred:
        # Do not graft a training entry onto a data/evaluation-only module.
        return False

    target = preferred[0]
    functions = target.get("functions")
    if not isinstance(functions, list):
        functions = []
        target["functions"] = functions
    functions.append({
        "name": "train_model",
        "signature": "(config, dataset) -> tuple",
        "pseudocode": (
            "1. Build or select a model for the experiment, reusing classes "
            "from this project when available.\n"
            "2. Infer the input feature dimension from dataset['X'].shape[1] "
            "and construct the model with that input size; never hardcode a "
            "feature count from config. Do not read `config.data.input_dim`; "
            "only use fields declared in config.py.\n"
            "3. Train it on dataset['X'] and dataset['y_next'] using config "
            "(short deterministic run; never leave an untrained stub).\n"
            "4. Return (model, history), where model.forward(x) is callable.\n"
            "5. Never return None; a minimal deterministic fallback model is "
            "allowed when no training data is available."
        ),
    })
    return True


MONITOR_HOOK_CALIBRATION_NAMES: tuple[str, ...] = ("fit_calibration", "fit")


def _method_names(methods: Any) -> set[str]:
    names: set[str] = set()
    if isinstance(methods, (list, tuple)):
        for item in methods:
            if isinstance(item, Mapping):
                name = _as_text(item.get("name"))
            else:
                name = _as_text(item)
            if name:
                names.add(name)
    return names


def ensure_monitor_entry_contract(blueprint: dict[str, Any]) -> bool:
    """P-391 (S-1): inject the runtime monitor contract into the blueprint.

    The integration probe requires every blueprint-declared concrete monitor
    class (name ending ``Monitor``, excluding abstract ``Base*`` classes) to
    expose ``score()`` plus ``fit_calibration()``/``fit()`` and the module to
    declare ``build_monitor_inputs(dataset, config=None)``.  p389 generated a
    378-line ``monitors.py`` with seven classes that only implemented
    ``update()``/``detect()`` because the blueprint never asked for hooks.

    The function is pure and idempotent: it only appends missing method/function
    declarations (never removes existing ``update()``/``detect()`` entries) and
    returns ``True`` when something was injected.
    """
    if not isinstance(blueprint, Mapping):
        return False
    files = _blueprint_file_entries(blueprint)
    if not files:
        return False

    targets: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for entry in files:
        classes = entry.get("classes")
        if not isinstance(classes, list):
            continue
        for cls in classes:
            if not isinstance(cls, dict):
                continue
            name = str(cls.get("name") or "")
            if name.endswith("Monitor") and not name.startswith("Base"):
                targets.append((entry, cls))
    if not targets:
        return False

    changed = False
    for _, cls in targets:
        methods = cls.get("methods")
        if not isinstance(methods, list):
            methods = []
            cls["methods"] = methods
        names = _method_names(methods)
        if "score" not in names:
            methods.append({
                "name": "score",
                "signature": "(self, model, dataset) -> ndarray",
                "pseudocode": (
                    "Compute one finite float score per test step from the "
                    "test split (use the keys returned by "
                    "build_monitor_inputs); return a non-empty, non-constant "
                    "1-D numpy float array. Keep update()/detect()/reset()."
                ),
            })
            changed = True
        if not any(name in names for name in MONITOR_HOOK_CALIBRATION_NAMES):
            methods.append({
                "name": "fit_calibration",
                "signature": "(self, model, dataset) -> None",
                "pseudocode": (
                    "Calibrate thresholds/parameters on the calibration split "
                    "before score() is called; accept (model, dataset) or a "
                    "compatible subset (fit() is accepted as an alias) and "
                    "store fitted state on self."
                ),
            })
            changed = True

    has_builder = any(
        "build_monitor_inputs" in _method_names(entry.get("functions"))
        for entry in files
    )
    if not has_builder:
        target_file = targets[0][0]
        functions = target_file.get("functions")
        if not isinstance(functions, list):
            functions = []
            target_file["functions"] = functions
        functions.append({
            "name": "build_monitor_inputs",
            "signature": "(dataset, config=None) -> dict",
            "pseudocode": (
                "Build the keyword-argument mapping passed to every monitor "
                "fit/score hook. Include every key the hooks read; derive "
                "missing keys such as controls/masks from dataset['X'] "
                "instead of filling them with zeros. Define this helper in "
                "exactly one module."
            ),
        })
        changed = True
    return changed


def _defined_names(code: str) -> set[str]:
    """Top-level and nested class/function names defined by one module.

    P-346: module-level assignments were missing, so a blueprint that declared
    a constant as ``required_symbols`` could never be satisfied — the gate
    reported ``missing symbol EPS`` even when the module had ``EPS = 1e-12``.
    Only top-level assignments count; a local of the same name inside a
    function must not satisfy a module-level contract.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def _top_level_exports(code: str) -> set[str]:
    """Top-level class/function/assignment names (P-296)."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return set()
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
    return names


def import_resolution_issues(files: Mapping[str, str]) -> list[str]:
    """P-296: report imports of a missing module whose symbol is local.

    Run b/g7-baseline-p294 (2026-12-05) renamed ``config.py`` to
    ``experiment_config.py`` in prose but three modules kept
    ``from experiment_config import Config`` and the module was never
    created, so the probe died at ``import_modules``.  Flag the stale import
    only when the imported name is defined by another delivered module, so
    third-party imports stay untouched.
    """
    import importlib.util
    import sys

    delivered = {
        str(name)[:-3]: code for name, code in files.items()
        if str(name).endswith(".py") and str(code).strip()
    }
    exported = {stem: _top_level_exports(code) for stem, code in delivered.items()}
    stdlib = set(getattr(sys, "stdlib_module_names", ()))
    issues: list[str] = []
    for file_name, code in delivered.items():
        try:
            tree = ast.parse(code)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            module = str(node.module or "")
            if not module or node.level or module in delivered:
                continue
            if module.split(".", 1)[0] in stdlib:
                continue
            try:
                if importlib.util.find_spec(module) is not None:
                    continue
            except (ImportError, ValueError, AttributeError):
                pass
            for alias in node.names:
                owners = sorted(
                    stem for stem, names in exported.items()
                    if stem != file_name and alias.name in names
                )
                if not owners:
                    continue
                target = owners[0]
                issues.append(
                    f"[{file_name}.py] imports '{alias.name}' from missing "
                    f"module '{module}'; '{alias.name}' is defined in "
                    f"'{target}.py' — use 'from {target} import {alias.name}'"
                )
                break
    return issues


def declared_symbols(
    blueprint: Mapping[str, Any], file_name: str,
) -> list[str]:
    """Blueprint-declared symbols for one file (B-34 M5).

    Kept public so the generator can check a module at its own boundary
    instead of waiting for the stage-exit gate.
    """
    wanted = _basename(file_name)
    return sorted({
        symbol for name, symbol in _declared_symbols(blueprint)
        if name == wanted
    })


def missing_symbols(
    blueprint: Mapping[str, Any], file_name: str, code: str,
) -> list[str]:
    """Declared symbols for *file_name* that *code* does not define."""
    wanted = declared_symbols(blueprint, file_name)
    if not wanted:
        return []
    defined = _defined_names(code)
    return [symbol for symbol in wanted if symbol not in defined]


# P-346: a declared constant that the blueprint only uses as a default value
# (``eps: float = EPS``) is easy for the model to inline as a literal.  That
# is semantically fine but violates the symbol contract, and p345 aborted a
# 34-minute Stage 10 on it.  The literal is still recoverable from the
# generated signature, so the constant can be restored deterministically.
_DEFAULT_CONST_RE = re.compile(
    r"([A-Za-z_]\w*)\s*(?::[^=,]*)?=\s*([A-Z][A-Z0-9_]*)\b"
)


def signature_default_constants(
    blueprint: Mapping[str, Any], file_name: str,
) -> dict[str, list[tuple[str, str]]]:
    """Map a declared constant to the ``(function, parameter)`` pairs using it."""
    wanted = _basename(file_name)
    mapping: dict[str, list[tuple[str, str]]] = {}
    for declared_file, function, signature in _declared_signatures(blueprint):
        if declared_file != wanted:
            continue
        for match in _DEFAULT_CONST_RE.finditer(str(signature or "")):
            parameter, constant = match.group(1), match.group(2)
            mapping.setdefault(constant, []).append((function, parameter))
    return mapping


def _generated_default_literals(code: str) -> dict[tuple[str, str], str]:
    """Map ``(function, parameter)`` to the literal default written in code."""
    tree = ast.parse(code)
    literals: dict[tuple[str, str], str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        positional = list(node.args.posonlyargs) + list(node.args.args)
        offset = len(positional) - len(node.args.defaults)
        for index, default in enumerate(node.args.defaults):
            parameter = positional[offset + index].arg
            if isinstance(default, ast.Constant) and isinstance(
                default.value, (bool, int, float, str),
            ):
                literals[(node.name, parameter)] = ast.unparse(default)
            elif (
                isinstance(default, ast.UnaryOp)
                and isinstance(default.op, ast.USub)
                and isinstance(default.operand, ast.Constant)
                and isinstance(default.operand.value, (int, float))
            ):
                literals[(node.name, parameter)] = ast.unparse(default)
    return literals


def _blueprint_file_entry(
    blueprint: Mapping[str, Any], file_name: str,
) -> Mapping[str, Any]:
    """Return the blueprint entry for one file (list or mapping form)."""
    wanted = _basename(file_name)
    entries = blueprint.get("files")
    if isinstance(entries, dict):
        entries = [
            {"name": key, **value} if isinstance(value, Mapping) else {"name": key}
            for key, value in entries.items()
        ]
    if isinstance(entries, list):
        for entry in entries:
            if isinstance(entry, Mapping) and _basename(
                str(entry.get("name") or ""),
            ) == wanted:
                return entry
    return {}


def blueprint_constant_values(
    blueprint: Mapping[str, Any], file_name: str,
) -> dict[str, str]:
    """Map declared constant names to their blueprint literal values.

    ``required_symbols`` may carry ``{name, type, value}`` entries (p345 did);
    those values are authoritative, so a constant the model inlined can be
    restored exactly instead of guessed from the generated defaults.
    """
    entry = _blueprint_file_entry(blueprint, file_name)
    raw = entry.get("required_symbols")
    if isinstance(raw, Mapping):
        raw = [
            {"name": key, **(value if isinstance(value, Mapping) else {})}
            for key, value in raw.items()
        ]
    if not isinstance(raw, list):
        return {}
    values: dict[str, str] = {}
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        name = str(item.get("name") or "").strip()
        if not name or "value" not in item:
            continue
        value = item.get("value")
        kind = str(item.get("type") or "").strip().lower()
        try:
            if kind == "float":
                value = float(value)
            elif kind == "int":
                value = int(value)
            elif kind == "bool":
                value = bool(value)
        except (TypeError, ValueError):
            continue
        if isinstance(value, (bool, int, float, str)):
            values[name] = repr(value)
    return values


def synthesize_constant_defaults(
    blueprint: Mapping[str, Any],
    file_name: str,
    code: str,
    missing: list[str] | tuple[str, ...],
) -> tuple[str, list[str]]:
    """Restore missing constants from the literal defaults the model wrote.

    Only literals are accepted.  A constant is skipped when it is referenced in
    the code (appending it after the ``def`` would raise ``NameError`` at
    import time) or when two blueprint call sites disagree on the value.
    """
    names = [name for name in dict.fromkeys(missing or []) if name]
    if not names or not str(code or "").strip():
        return code, []
    declared = signature_default_constants(blueprint, file_name)
    declared_values = blueprint_constant_values(blueprint, file_name)
    if not declared and not declared_values:
        return code, []
    try:
        literals = _generated_default_literals(code)
    except SyntaxError:
        return code, []

    lines: list[str] = []
    synthesized: list[str] = []
    for name in names:
        if re.search(rf"\b{re.escape(name)}\b", code):
            continue
        value_text = declared_values.get(name)
        if value_text is None:
            pairs = declared.get(name)
            if not pairs:
                continue
            values = {
                literals[(function, parameter)]
                for function, parameter in pairs
                if (function, parameter) in literals
            }
            if len(values) != 1:
                continue
            value_text = values.pop()
        lines.append(f"{name} = {value_text}")
        synthesized.append(name)
    if not lines:
        return code, []
    block = (
        "\n\n# P-346: restored from blueprint signature defaults\n"
        + "\n".join(lines)
        + "\n"
    )
    fixed = str(code).rstrip() + block
    try:
        ast.parse(fixed)
    except SyntaxError:
        return code, []
    return fixed, synthesized


def symbol_contract_block(
    blueprint: Mapping[str, Any] | None,
    files: Mapping[str, str] | None = None,
    *,
    limit_files: set[str] | None = None,
    max_chars: int = 2000,
) -> str:
    """Compact per-file symbol contract for prompts (P-231 D-2).

    A blueprint digest cut to the first N characters happens to contain only
    the first module's pseudocode (run O: 54 KB blueprint, ``main.py`` never
    appeared in the first 4 000), so repair prompts asked the model to
    "preserve every declared name" while hiding those names.  This block lists
    only what matters — file and declared symbols — and marks which ones the
    current code already defines.

    ``files`` is optional: without it the block lists names only, which is
    enough when the file does not exist yet (entrypoint generation).
    """
    if not blueprint:
        return ""
    declared: dict[str, list[str]] = {}
    for name, symbol in _declared_symbols(blueprint):
        if limit_files is not None and name not in limit_files:
            continue
        declared.setdefault(name, []).append(symbol)
    if not declared:
        return ""

    lines: list[str] = []
    used = 0
    for name in sorted(declared):
        symbols = sorted(set(declared[name]))
        code = (files or {}).get(name)
        defined = _defined_names(code) if code is not None else None
        if defined is None:
            rendered = ", ".join(symbols)
        else:
            rendered = ", ".join(
                symbol + (" (defined)" if symbol in defined else " (MISSING)")
                for symbol in symbols
            )
        line = f"- {name}: {rendered}"
        if used + len(line) + 1 > max_chars:
            lines.append(f"- ... ({len(declared)} declared file(s), truncated)")
            break
        lines.append(line)
        used += len(line) + 1
    return "\n".join(lines)


def file_generation_contract_block(
    blueprint: Mapping[str, Any] | None,
    file_name: str,
    *,
    allowed_local: Iterable[str] = (),
    generated: Mapping[str, str] | None = None,
    metric: str = "",
    max_chars: int = 2500,
) -> str:
    """Contract-first per-file prompt block (B-39 M1 / P-340).

    Names what THIS file must define and which project-local modules it may
    import, so the generator cannot invent a cross-module name that another
    file never exports (the ``get_dataset`` drift seen on the B station).
    For ``main.py`` it also states the entrypoint template the harness checks.

    Only declarations are included — never the blueprint body or dependency
    source — so the block stays small and cannot make truncation worse
    (RESEARCH R-1).  Returns ``""`` when no blueprint is available, keeping
    the legacy prompt untouched.
    """
    if not blueprint:
        return ""
    name = _basename(file_name)
    registry = build_contract_registry(blueprint)
    symbols = registry.for_file(name)

    local: list[str] = []
    for module in allowed_local:
        base = _basename(str(module))
        if base.endswith(".py") and base != name and base not in local:
            local.append(base)
    local.sort()

    lines = [
        "## FILE CONTRACT (machine-checked — B-39 M1)",
        f"- File: `{name}`",
    ]
    unique_symbols = {symbol.name: symbol for symbol in symbols}
    if unique_symbols:
        lines.append(
            "- Declared symbols for this file (define every one at module "
            "top level):"
        )
        for symbol in unique_symbols.values():
            rendered = (
                symbol.signature.text
                if symbol.signature is not None
                else ""
            )
            lines.append(f"  - `{symbol.name}{rendered}`")
    elif name != "main.py":
        lines.append(
            "- No named symbols are declared; keep the module self-contained."
        )
    lines.append(
        "- Implement real logic for every declared name; no placeholders "
        "(`pass`, `...`, `raise NotImplementedError`)."
    )

    if local:
        lines.append("- Allowed local imports (module → usable symbols):")
        for module in local:
            declared = sorted({symbol.name for symbol in registry.for_file(module)})
            if not declared:
                code = (generated or {}).get(module, "")
                if code:
                    declared = sorted(_top_level_exports(code))
            rendered = ", ".join(f"`{item}`" for item in declared[:20])
            lines.append(f"  - `{module}` → {rendered or '(no declared symbols)'}")
        lines.append(
            "- Do NOT import from any other project module; do NOT call names "
            "not listed above."
        )
    else:
        lines.append(
            "- Do NOT import project-local modules; only stdlib/third-party "
            "imports are allowed."
        )

    if name == "main.py":
        metric_name = str(metric or "").strip() or "<declared metric>"
        lines.extend([
            "## ENTRYPOINT CONTRACT (mandatory)",
            "- The harness runs `python main.py` with no CLI arguments.",
            '- End the file with `if __name__ == "__main__": main()` (or the '
            "existing zero-argument entry).",
            "- Print exactly one line starting with `METRIC_DEF:` and the "
            f"metric name `{metric_name}`.",
            f"- Print the primary metric value line `{metric_name}: <float>` "
            "so Stage 12 can parse the scalar.",
            "- Print exactly one `METRICS_JSON:` line with compact JSON: "
            "metric, value, n_eval, per_condition, source, aggregation. "
            "value is the macro mean of per-condition means over the plan's "
            "declared conditions; per_condition uses the plan condition "
            "names; n_eval is the total number of underlying evaluation "
            "records; aggregation is \"mean\".",
            "- Import project modules explicitly; never re-implement their "
            "functions.",
        ])

    text = "\n".join(lines)
    if len(text) <= max_chars:
        return text
    cut = text[: max(0, max_chars - 48)].rsplit("\n", 1)[0]
    return cut + "\n- ... (contract truncated: too many declarations)"


def check_symbol_contract(
    blueprint: Mapping[str, Any], files: Mapping[str, str],
) -> list[EvidenceFailure]:
    """Declared symbols of a delivered file must exist in that file's AST.

    A file-level gate cannot tell "module delivered" from "module delivered
    but hollow"; this is the cheap structural check that closes that gap.
    Missing files are left to ``check_declared_files`` so a single root cause
    is not reported twice.
    """
    declared = _declared_symbols(blueprint)
    delivered = {_basename(name): code for name, code in files.items()}
    failures: list[EvidenceFailure] = []
    missing: list[str] = []
    for file_name, symbol in declared:
        code = delivered.get(file_name)
        if code is None:
            continue
        if symbol not in _defined_names(code):
            missing.append(f"{file_name}:{symbol}")
    if missing:
        failures.append(EvidenceFailure(
            code="blueprint_symbols_missing",
            detail="declared symbols not found in the delivered code: "
            + ", ".join(sorted(set(missing))),
        ))
    for file_name, code in delivered.items():
        for issue in signature_mismatches(blueprint, file_name, code):
            failures.append(EvidenceFailure(
                code="blueprint_signature_mismatch",
                detail=f"{file_name}:{issue}",
            ))
    failures.extend(check_entrypoint_calls(blueprint, files))
    return failures


# ---------------------------------------------------------------------------
# Individual gates
# ---------------------------------------------------------------------------


def check_declared_files(
    blueprint: Mapping[str, Any], files: Mapping[str, str],
) -> list[EvidenceFailure]:
    """Every non-optional blueprint file must exist in the delivery."""
    delivered = {_basename(name) for name in files}
    missing = sorted(
        name for name, optional in _declared_files(blueprint)
        if not optional and _basename(name) not in delivered
    )
    if not missing:
        return []
    return [EvidenceFailure(
        code="blueprint_files_missing",
        detail="blueprint declares ordered files that were not delivered: "
        + ", ".join(missing),
    )]


def _metric_from_text(text: str) -> str:
    match = _METRIC_DEF_RE.search(str(text or ""))
    if not match:
        return ""
    value = match.group(1).strip().rstrip(".,;:'\"")
    # P-343: a dynamic expression (``"METRIC_DEF:" + metric_name``) is not a
    # literal name; report it as unparseable instead of comparing garbage.
    if any(char in value for char in ('"', "'", "+")):
        return ""
    return value


def entrypoint_metric_name(code: str) -> str:
    """Metric name printed by ``main.py``.

    P-202 (F-1): the previous version regex-scanned the whole file, so a
    commented-out or docstring mention could hijack the gate.  Prefer the
    literal actually passed to ``print(...)`` (AST drops comments and keeps
    docstrings out of ``Call.args``), then fall back to a line scan that
    skips comment lines.
    """
    text = str(code or "")
    if not text.strip():
        return ""
    tree: ast.Module | None
    try:
        tree = ast.parse(text)
    except SyntaxError:
        tree = None
    if tree is not None:
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "print"
            ):
                continue
            for arg in node.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    found = _metric_from_text(arg.value)
                    if found:
                        return found
    for line in text.splitlines():
        if line.strip().startswith("#"):
            continue
        found = _metric_from_text(line)
        if found:
            return found
    return ""


def entrypoint_contract_issues(code: str, metric: str = "") -> list[str]:
    """P-342: entrypoint issues plus the ``METRIC_DEF`` name check.

    Moved out of ``_code_generation`` so the CodeAgent late-write guard and the
    Stage repair paths compare the *same* messages (the stage wrapper delegates
    here).  The metric comparison is exact after ``normalize_metric`` — never a
    fuzzy match (P-328 semantics).
    """
    issues = list(entrypoint_issues(code, metric=metric or None))
    if not metric:
        return issues
    actual = entrypoint_metric_name(code)
    if actual and normalize_metric(actual) != normalize_metric(metric):
        # P-342 (D-342-7): the rejection carries the exact expected literal so
        # the retry can copy it instead of re-guessing an abbreviation.
        issues.append(
            f"METRIC_DEF names {actual!r} but the blueprint metric is "
            f"{metric!r} (expected_literal={metric!r})"
        )
    return issues


def _parses_source(code: str) -> bool:
    try:
        ast.parse(code)
    except (SyntaxError, ValueError):
        return False
    return True


def _config_class_fields(node: ast.ClassDef) -> tuple[set[str], bool]:
    """Return (allowed attribute names, dynamic flag) for a config class."""
    fields: set[str] = set()
    dynamic = False
    for item in node.body:
        if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            fields.add(item.target.id)
        elif isinstance(item, ast.Assign):
            for target in item.targets:
                if isinstance(target, ast.Name):
                    fields.add(target.id)
        elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fields.add(item.name)
            if item.name in ("__getattr__", "__getattribute__"):
                dynamic = True
            if item.name == "__init__" and item.args.kwarg is not None:
                dynamic = True
            for sub in ast.walk(item):
                if (
                    isinstance(sub, ast.Attribute)
                    and isinstance(sub.ctx, ast.Store)
                    and isinstance(sub.value, ast.Name)
                    and sub.value.id == "self"
                ):
                    fields.add(sub.attr)
    return fields, dynamic


def _extract_config_schema(files: Mapping[str, str]) -> _ConfigSchema:
    """Best-effort static field set of the project's config class(es)."""
    class_names: list[str] = []
    fields: set[str] = set()
    dynamic = False
    found = False
    for name, code in sorted(files.items()):
        if not name.endswith(".py"):
            continue
        if Path(name).stem not in _CONFIG_MODULE_STEMS:
            continue
        try:
            tree = ast.parse(str(code or ""))
        except (SyntaxError, ValueError):
            continue
        classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
        candidates = [c for c in classes if c.name == "Config"]
        candidates.extend(
            sorted(
                (c for c in classes if c.name != "Config" and c.name.endswith("Config")),
                key=lambda c: c.name,
            )
        )
        if not candidates:
            continue
        found = True
        class_map = {c.name: c for c in classes}
        visited: set[str] = set()

        def collect(node: ast.ClassDef) -> None:
            nonlocal dynamic
            if node.name in visited:
                return
            visited.add(node.name)
            class_names.append(node.name)
            for base in node.bases:
                if isinstance(base, ast.Name):
                    if base.id in class_map:
                        collect(class_map[base.id])
                    elif base.id not in ("object",):
                        # Unknown/inherited base fields cannot be enumerated
                        # safely; skip the guard rather than risk false positives.
                        dynamic = True
                elif not (
                    isinstance(base, ast.Attribute)
                    and base.attr == "object"
                ):
                    dynamic = True
            local_fields, local_dynamic = _config_class_fields(node)
            fields.update(local_fields)
            dynamic = dynamic or local_dynamic

        for candidate in candidates:
            collect(candidate)
    unique_names = list(dict.fromkeys(class_names))
    class_name = (
        unique_names[0]
        if len(unique_names) == 1
        else " / ".join(unique_names)
    )
    return _ConfigSchema(
        found=found,
        class_name=class_name,
        fields=frozenset(fields),
        dynamic=dynamic,
    )


def _config_attr_references(files: Mapping[str, str]) -> dict[str, set[str]]:
    refs: dict[str, set[str]] = {}
    for name, code in files.items():
        if not name.endswith(".py"):
            continue
        if Path(name).stem in _CONFIG_MODULE_STEMS:
            continue
        try:
            tree = ast.parse(str(code or ""))
        except (SyntaxError, ValueError):
            continue
        attrs: set[str] = set()
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.ctx, ast.Load)
                and isinstance(node.value, ast.Name)
                and node.value.id.lower() in _CONFIG_ALIASES
                and not node.attr.startswith("_")
            ):
                attrs.add(node.attr)
        if attrs:
            refs[name] = attrs
    return refs


def config_contract_delta_problems(
    before: Mapping[str, str],
    after: Mapping[str, str],
    changed: Iterable[str] | None = None,
) -> dict[str, list[str]]:
    """P-396 (S-2): new ``config.<attr>`` reads not declared by config class.

    Returns ``{responsible_file: [message, ...]}``.  Only new regressions are
    reported; dynamic config classes and projects without a statically
    enumerable config class are ignored to avoid false positives.
    """
    if not CONFIG_CONTRACT_GUARD_ENABLED:
        return {}
    schema_before = _extract_config_schema(before)
    schema_after = _extract_config_schema(after)
    if schema_before.dynamic or schema_after.dynamic:
        return {}
    if not schema_before.found and not schema_after.found:
        return {}
    if not schema_after.fields and not schema_after.found:
        # The config module/class disappeared in the candidate; only treat
        # refs as new when there used to be a schema to violate.
        if not schema_before.found:
            return {}
    allowed_before = schema_before.fields
    allowed_after = schema_after.fields
    class_name = (
        schema_after.class_name
        or schema_before.class_name
        or "config class"
    )
    refs_before = _config_attr_references(before)
    refs_after = _config_attr_references(after)
    changed_set = set(changed) if changed is not None else None
    config_changed = sorted(
        name
        for name in (changed_set or set())
        if name.endswith(".py") and Path(name).stem in _CONFIG_MODULE_STEMS
    )
    problems: dict[str, list[str]] = {}
    for fname in sorted(set(refs_before) | set(refs_after)):
        unknown_before = refs_before.get(fname, set()) - allowed_before
        unknown_after = refs_after.get(fname, set()) - allowed_after
        new_attrs = sorted(unknown_after - unknown_before)
        if not new_attrs:
            continue
        if changed_set is None or fname in changed_set:
            owner = fname
        elif config_changed:
            owner = config_changed[0]
        else:
            continue
        for attr in new_attrs:
            problems.setdefault(owner, []).append(
                f"config contract: {fname} reads config.{attr} "
                f"not declared by {class_name}"
            )
    return problems


def contract_delta_problems(
    before: Mapping[str, str],
    after: Mapping[str, str],
    blueprint: Mapping[str, Any] | None = None,
    metric: str = "",
) -> list[str]:
    """P-342: contract problems *introduced* by a late write.

    Only three mechanical classes: syntax regression, entrypoint regression and
    per-file declared-symbol loss.  Inherited problems never block a write
    (P-234).  Messages are byte-identical to ``_new_contract_issues`` so the
    Stage wrapper can delegate without changing any existing assertion.
    """
    problems: list[str] = []
    for name, code in sorted(after.items()):
        if not name.endswith(".py") or not str(code).strip():
            continue
        try:
            ast.parse(code)
        except (SyntaxError, ValueError) as exc:
            if not _parses_source(before.get(name, "")):
                continue  # already broken before this change
            line = getattr(exc, "lineno", None)
            msg = getattr(exc, "msg", None) or str(exc)
            problems.append(
                f"{name}: syntax error ({msg}, line {line})"
            )
    before_entry = set(entrypoint_contract_issues(
        before.get("main.py", ""), metric,
    ))
    for issue in entrypoint_contract_issues(after.get("main.py", ""), metric):
        if issue not in before_entry:
            problems.append(f"main.py: {issue}")
    if blueprint:
        for name in sorted(set(before) | set(after)):
            if not name.endswith(".py"):
                continue
            lost = sorted(
                set(missing_symbols(blueprint, name, after.get(name, "")))
                - set(missing_symbols(blueprint, name, before.get(name, "")))
            )
            if lost:
                problems.append(
                    f"symbol contract: {name} loses {', '.join(lost[:6])}"
                )
    return problems


def blueprint_metric(blueprint: Mapping[str, Any] | None) -> str:
    """Metric name declared by the blueprint (B-34 M6)."""
    if not isinstance(blueprint, Mapping):
        return ""
    return _find_metric(blueprint)


def ensure_metric_declaration(
    blueprint: dict[str, Any] | None,
    metric: str,
) -> bool:
    """Stamp the authoritative metric into the blueprint (B-38 M2-A).

    The architecture prompt asks the model to declare ``metric``; a model that
    forgets or invents one must not be able to desynchronise the blueprint, the
    entrypoint and the evidence gate.  Returns ``True`` when the blueprint was
    changed.
    """
    if not isinstance(blueprint, dict):
        return False
    key = str(metric or "").strip()
    if not key:
        return False
    declared = str(blueprint.get("metric") or "").strip()
    if declared == key:
        return False
    # Keep a real blueprint metric when the caller only has the config
    # placeholder (B-34 M6: the document's declared metric wins).  A real
    # authoritative metric still overrides a conflicting declaration (M2-A).
    if declared and is_placeholder_metric(key) and not is_placeholder_metric(declared):
        return False
    blueprint["metric"] = key
    return True


def resolve_metric(stage_dir: str | Path, fallback: str = "") -> str:
    """Effective metric: the blueprint's declaration, else ``fallback``.

    Run J failed with ``metric_mismatch`` because the entrypoint was prompted
    with ``config.experiment.metric_key`` (``primary_metric``) while the
    blueprint declared ``early_detection_roc_auc``.  Generation must use the
    same name the exit gate will check.
    """
    try:
        declared = blueprint_metric(load_blueprint(Path(stage_dir)))
    except Exception:  # noqa: BLE001 - a missing blueprint is the fallback case
        declared = ""
    if not declared and fallback:
        # B-38 M2-A: new blueprints are stamped before writing; this branch is
        # the legacy/resume migration path and must be visible in the log.
        logger.warning(
            "blueprint declares no metric; using fallback %r", fallback,
        )
    return declared or str(fallback or "")


def check_metric_consistency(
    declared: str, files: Mapping[str, str],
) -> list[EvidenceFailure]:
    """The entrypoint's ``METRIC_DEF`` must name the declared metric."""
    if not declared:
        return []
    main_code = files.get("main.py", "")
    actual = entrypoint_metric_name(main_code)
    if not actual:
        return [EvidenceFailure(
            code="metric_not_printed",
            detail="main.py does not print a parseable METRIC_DEF line",
        )]
    if normalize_metric(actual) != normalize_metric(declared):
        return [EvidenceFailure(
            code="metric_mismatch",
            detail=f"blueprint metric {declared!r} != METRIC_DEF {actual!r}",
        )]
    return []


def _strip_comments(text: str) -> str:
    """Drop ``#`` comments while leaving code and string literals intact.

    B-34 (F-1/F-5): comments are a lexical category, so a source name that
    only appears in a comment must not satisfy the data-source gate, and
    ``np.random`` mentioned in a comment must not mark the delivery as
    synthetic.  The text is returned unchanged whenever it cannot be
    tokenised — a gate must not change behaviour just because a file does
    not parse (the entrypoint would already fail elsewhere).
    """
    source = str(text or "")
    if not source.strip():
        return source
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return source
    columns: dict[int, int] = {}
    for token in tokens:
        if token.type == tokenize.COMMENT:
            row, col = token.start
            columns[row] = min(col, columns.get(row, col))
    if not columns:
        return source
    lines = source.splitlines(keepends=True)
    out: list[str] = []
    for index, line in enumerate(lines, start=1):
        col = columns.get(index)
        if col is None:
            out.append(line)
            continue
        out.append(line[:col].rstrip() + ("\n" if line.endswith("\n") else ""))
    return "".join(out)


def check_data_source(
    blueprint: Mapping[str, Any], files: Mapping[str, str],
) -> tuple[list[str], bool]:
    """Return ``(warnings, synthetic_data)`` for declared data sources."""
    sources = _find_data_sources(blueprint)
    if not sources:
        return [], False
    blob = "\n".join(_strip_comments(code) for code in files.values()).lower()
    warnings = [
        f"declared data source {source!r} not found in generated code"
        for source in sources if source.lower() not in blob
    ]
    if not warnings:
        return [], False
    synthetic = bool(re.search(r"np\.random|numpy\.random|random\.(?:rand|uniform|normal)",
                               blob))
    return warnings, synthetic


def _is_config_name(name: str) -> bool:
    return any(name.endswith(suffix) for suffix in _CONFIG_SUFFIXES)


def _is_non_compute_name(name: str) -> bool:
    return name in _NON_COMPUTE_NAMES or name.startswith(_NON_COMPUTE_PREFIXES)


def _class_has_behavior(node: ast.ClassDef) -> bool:
    """True when a class defines a method with a non-trivial body.

    B-34 (F-2): a suffix alone does not make a class configuration.  A
    ``KernelConfig`` that implements ``compute`` is real compute, while a
    declarative class only carries fields, docstrings and ``pass`` bodies.
    """
    for item in node.body:
        if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for stmt in item.body:
            if isinstance(stmt, ast.Pass):
                continue
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
                continue  # docstring
            return True
    return False


def count_compute_units(files: Mapping[str, str]) -> int:
    """Count top-level classes/functions that are not configuration wrappers."""
    total = 0
    for name, code in files.items():
        if not name.endswith(".py") or not code:
            continue
        try:
            tree = ast.parse(code)
        except SyntaxError:
            continue
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                if _is_config_name(node.name) and not _class_has_behavior(node):
                    continue
                total += 1
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not _is_non_compute_name(node.name) and not _is_config_name(node.name):
                    total += 1
    return total


def check_compute_presence(files: Mapping[str, str]) -> list[EvidenceFailure]:
    """A config-only package passes ``returncode == 0`` and proves nothing."""
    if count_compute_units(files) > 0:
        return []
    return [EvidenceFailure(
        code="no_compute_unit",
        detail="no non-Config class or function found — delivery looks like "
        "a configuration self-check, not an experiment",
    )]


# ---------------------------------------------------------------------------
# Aggregate
# ---------------------------------------------------------------------------


def collect_delivered(
    files: Mapping[str, str], delivered_dir: Path | None = None,
) -> dict[str, str]:
    """Files the stage is about to ship.

    P-202 (N-1): the gate used to read only the in-memory mapping, so a stale
    ``experiment/main.py`` left over from an earlier run could be judged while
    the mapping said otherwise.  Disk wins whenever the file exists.
    """
    merged = dict(files)
    if delivered_dir is None:
        return merged
    base = Path(delivered_dir)
    if not base.is_dir():
        return merged
    for path in sorted(base.glob("*.py")):
        try:
            merged[path.name] = path.read_text(encoding="utf-8")
        except OSError:  # noqa: PERF203 - one unreadable file must not abort
            continue
    return merged


def evaluate_stage10_evidence(
    *,
    stage_dir: Path,
    files: Mapping[str, str],
    metric: str,
    delivered_dir: Path | None = None,
    metrics: Mapping[str, Any] | None = None,
    metric_direction: str = "",
    n_eval: int | None = None,
    baseline: float | None = None,
    canary: float | None = None,
) -> EvidenceReport:
    """Run all M2 gates and return the aggregate report.

    P-256 (R-253d): when numeric ``metrics`` are available (for example a
    smoke ``results.json`` from an earlier attempt), the value-level
    ``validate_metrics`` contract runs alongside the name-only consistency
    check; without values the gate keeps its previous static behaviour.
    """
    report = EvidenceReport()
    delivered = collect_delivered(files, delivered_dir)
    blueprint = load_blueprint(stage_dir)
    if blueprint is None:
        # P-230 (B-3): fail closed.  Run N shipped DONE while this was a
        # warning, with every file/metric/data gate silently skipped.
        report.failures.append(EvidenceFailure(
            code="blueprint_unavailable",
            detail=(
                "architecture blueprint missing or unparsable — file/metric/"
                "data gates cannot run (see codegen_decision.json)"
            ),
        ))
    else:
        report.failures.extend(check_declared_files(blueprint, delivered))
        report.failures.extend(check_symbol_contract(blueprint, delivered))
        declared_metric = _find_metric(blueprint) or str(metric or "")
        report.failures.extend(check_metric_consistency(declared_metric, delivered))
        if metrics is not None:
            contract = validate_metrics(
                dict(metrics),
                metric_key=declared_metric,
                direction=metric_direction,
                source="structured",
                n_eval=n_eval,
                baseline=baseline,
                canary=canary,
            )
            for issue in contract.failures:
                report.failures.append(EvidenceFailure(
                    code=f"metric_contract_{issue.code}",
                    detail=issue.detail,
                ))
            for issue in contract.warnings:
                report.warnings.append(f"metric_contract_{issue.code}: {issue.detail}")
        warnings, synthetic = check_data_source(blueprint, delivered)
        report.warnings.extend(warnings)
        report.synthetic_data = synthetic
    report.failures.extend(check_compute_presence(delivered))
    return report


def write_evidence_report(stage_dir: Path, report: EvidenceReport) -> Path:
    """Persist the report; failures stay readable after the stage fails."""
    path = safe_join(stage_dir, EVIDENCE_NAME)
    path.write_text(
        json.dumps(report.as_dict(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


def call_site_issues(files: Mapping[str, str]) -> list[str]:
    """P-303 (M3): calls that cannot bind to a local function definition.

    ``signature_mismatches`` compares the blueprint's declared signature with
    the implementation; it never looks at how another module *calls* that
    function (p301: ``_inject_regime_shift`` was called with five positional
    arguments while the definition accepted four).  This check is
    intentionally high-precision: it reports only definite ``TypeError`` cases
    — too many positional arguments, a keyword name the definition cannot
    accept, or a required positional argument the call never supplies — and
    skips anything involving ``*args`` / ``**kwargs``.
    """
    trees: dict[str, ast.Module] = {}
    for name, code in files.items():
        if not str(name).endswith(".py") or not str(code).strip():
            continue
        try:
            trees[str(name)] = ast.parse(str(code))
        except SyntaxError:
            continue

    definitions: dict[tuple[str, str], ast.FunctionDef | ast.AsyncFunctionDef] = {}
    for name, tree in trees.items():
        stem = name[:-3]
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                definitions[(stem, node.name)] = node

    issues: list[str] = []
    for name, tree in trees.items():
        stem = name[:-3]
        from_imports: dict[str, tuple[str, str]] = {}
        module_aliases: dict[str, str] = {}
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                source = node.module.rsplit(".", 1)[-1]
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    from_imports[alias.asname or alias.name] = (source, alias.name)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    source = alias.name.rsplit(".", 1)[-1]
                    module_aliases[alias.asname or alias.name] = source

        for call in ast.walk(tree):
            if not isinstance(call, ast.Call):
                continue
            target: tuple[str, str] | None = None
            if isinstance(call.func, ast.Name):
                target = from_imports.get(call.func.id)
            elif isinstance(call.func, ast.Attribute) and isinstance(
                call.func.value, ast.Name
            ):
                source = module_aliases.get(call.func.value.id)
                if source:
                    target = (source, call.func.attr)
            if target is None or target not in definitions:
                continue
            definition = definitions[target]
            args = definition.args
            if args.vararg is not None:
                continue
            positional = list(args.posonlyargs) + list(args.args)
            if any(isinstance(arg, ast.Starred) for arg in call.args):
                continue
            if any(keyword.arg is None for keyword in call.keywords):
                continue
            if len(call.args) > len(positional):
                issues.append(
                    f"[{name}] {target[1]}() called with {len(call.args)} "
                    f"positional argument(s) but '{target[0]}.py' defines "
                    f"{len(positional)}"
                )
                continue
            if args.kwarg is None:
                accepted = {arg.arg for arg in positional}
                accepted |= {arg.arg for arg in args.kwonlyargs}
                unknown = sorted(
                    {
                        keyword.arg
                        for keyword in call.keywords
                        if keyword.arg and keyword.arg not in accepted
                    }
                )
                if unknown:
                    issues.append(
                        f"[{name}] {target[1]}() passes unknown keyword(s) "
                        f"{', '.join(unknown)}; '{target[0]}.py' accepts "
                        f"{', '.join(sorted(accepted)) or 'none'}"
                    )
            # P-327: a call that omits a required positional parameter is the
            # mirror image of the too-many case (p323: ``build_monitor_inputs()``
            # needed dataset/model/config and failed only at probe time).
            required = max(0, len(positional) - len(args.defaults))
            supplied = {arg.arg for arg in positional[: len(call.args)]}
            supplied |= {
                keyword.arg for keyword in call.keywords if keyword.arg
            }
            missing = [
                arg.arg for arg in positional[:required]
                if arg.arg not in supplied
            ]
            if missing:
                issues.append(
                    f"[{name}] {target[1]}() is missing required argument(s) "
                    f"{', '.join(missing)}; '{target[0]}.py' defines "
                    f"({', '.join(arg.arg for arg in positional)})"
                )
    return issues
