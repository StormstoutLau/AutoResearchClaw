"""R-1 (P-242): Stage 10 integration probe.

Stage 10 used to accept a generated experiment that could not run as a whole
(``data.get_dataset()`` returned ``None``, the model raised a matmul shape
error, monitors were instantiated with the wrong argument).  The probe first
runs the generated modules *directly* and reports the first broken contract;
P-271 then runs ``main.py`` once and rejects silent harness fallbacks
(``WARN: train_model:`` / ``fit_calibration`` / ``score``) that per-step
checks cannot see.
"""

from __future__ import annotations

import ast
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path

from researchclaw.pipeline.contract_registry import (
    DATA_ENTRY_PREFIXES,
    DATA_ENTRY_SUFFIX,
    TRAIN_ENTRY_NAMES,
)

logger = logging.getLogger(__name__)


@dataclass
class ProbeResult:
    """Outcome of one probe run against a generated experiment directory."""

    ok: bool
    failed_step: str | None = None
    error: str = ""
    steps: list[dict] = field(default_factory=list)
    elapsed_sec: float = 0.0
    files: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)
    # P-250 (W4): three-layer outcome.  ``ok`` keeps its raw meaning; callers
    # that enable ``layers="v2"`` gate on ``layer == "hard_fail"`` instead.
    layer: str = "unknown"  # hard_fail / soft_warn / unknown / ok
    code: str = ""
    # P-300: every contract failure found in one probe run.  ``failed_step`` /
    # ``error`` stay the first failure so existing callers keep working.
    failures: list[dict] = field(default_factory=list)


# P-250 (W4): optional dependencies that may be absent on a worker.  A
# ``ModuleNotFoundError`` naming one of these is a soft warning, not a broken
# contract; any other import failure stays hard.
OPTIONAL_DEPENDENCIES = frozenset({
    "torch_geometric", "torch_scatter", "dgl", "xgboost", "lightgbm",
    "catboost", "cv2", "skimage", "tensorflow", "jax", "optuna", "wandb",
    "mlflow",
})

_MISSING_MODULE_RE = re.compile(r"No module named '([^']+)'")
_SEMANTIC_RE = re.compile(
    r"\b(KeyError|IndexError|ValueError)\b.*"
    r"(shape|length|window|key|missing|dimension|size)",
    re.IGNORECASE | re.DOTALL,
)


def _missing_module_name(text: str) -> str:
    match = _MISSING_MODULE_RE.search(str(text or ""))
    return match.group(1) if match else ""


def _classify_failure(
    failed_step: str | None, error: str, layers: str,
) -> tuple[str, str]:
    """Map a probe failure to ``(layer, code)`` (P-250 W4)."""
    if layers != "v2":
        return "hard_fail", str(failed_step or "probe_error")
    step = str(failed_step or "")
    text = str(error or "")
    if not step or step in ("timeout", "probe_error"):
        return "hard_fail", step or "probe_error"
    if step == "import_modules":
        name = _missing_module_name(text)
        if name and name.split(".")[0] in OPTIONAL_DEPENDENCIES:
            return "soft_warn", "optional_dep_missing"
        return "hard_fail", "import_failed"
    if step.startswith("monitor:"):
        if "builder monitor inputs mismatch" in text:
            return "unknown", "monitor_input_mismatch"
        if "constant" in text and "std=0" in text:
            if "repeat" in text:
                return "hard_fail", "monitor_constant_2"
            return "soft_warn", "monitor_constant_first"
        if _SEMANTIC_RE.search(text):
            return "unknown", "monitor_input_mismatch"
        return "hard_fail", "monitor_failed"
    return "hard_fail", step


# P-243 (H-1): only the missing-entry failure may be described as "no
# module-level entry"; a runtime exception from an existing entry must keep its
# own error text.  The probe uses these exact messages for the missing cases.
MISSING_TRAIN_ENTRY = "no white-listed training entry found"
MISSING_DATA_ENTRY = "no white-listed data entry found"

# P-260 v1.1 review: generated code sometimes assumes a config field that
# config.py never declares (the B-station run read ``config.data.input_dim``
# inside a ``dataset.get`` default argument, which Python evaluates eagerly).
# The same speculation can surface from ``get_dataset`` (reported at
# ``data_entry``) or from ``train_model`` (reported at ``train``), so the
# hint must fire for both steps.
_ATTR_ERROR_RE = re.compile(r"has no attribute '(\w+)'")

# P-345: p344's adjoint monitors detached the hidden state and then asked
# autograd for its gradient; the repair hint must forbid the allow_unused
# band-aid and point at the detach instead.
_DETACHED_GRAD_RE = re.compile(
    r"differentiated Tensor.*not have been used in the graph|"
    r"does not require grad",
    re.IGNORECASE,
)


def _config_field_hint(attr: str) -> str:
    """Repair guidance for a speculative config-field lookup (P-260)."""
    return (
        f"\n\nConfig field mismatch: the code reads a config field "
        f"('{attr}') that config.py does not declare. Do not read "
        "speculative fields such as `config.data.input_dim`; only use "
        "fields declared in config.py. Derive the feature dimension from "
        "`dataset['X'].shape[1]` and use 1 or a declared config field only "
        "as a fallback. Never put a speculative `config...` lookup in a "
        "`dataset.get(..., default)` argument because the default is "
        "evaluated eagerly."
    )


# P-284: the probe whitelists come from the single contract registry, not a
# separate copy inside the embedded script.
_ENTRY_DATA_PREFIXES = DATA_ENTRY_PREFIXES
_ENTRY_DATA_SUFFIX = DATA_ENTRY_SUFFIX


def _function_has_return(node: ast.AST) -> bool:
    """True when ``node`` contains a return outside nested functions/classes."""
    stack = list(getattr(node, "body", []) or [])
    while stack:
        child = stack.pop()
        if isinstance(
            child,
            (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef),
        ):
            continue
        if isinstance(child, ast.Return):
            return True
        stack.extend(ast.iter_child_nodes(child))
    return False


def check_entry_completeness(files: dict[str, str]) -> list[str]:
    """P-262: flag a data entry that cannot return a dataset.

    A generated module can be syntactically valid and still end in the middle
    of ``get_dataset``.  B station run b12 produced a 381-line ``data.py`` that
    stopped right after the split fractions, so ``get_dataset`` implicitly
    returned ``None``; compile/smoke passed and the probe only reported
    ``dataset_none``.  This static check names the file and function before the
    probe runs.
    """
    warnings: list[str] = []
    for fname, code in files.items():
        if not str(fname).endswith(".py") or not isinstance(code, str):
            continue
        try:
            tree = ast.parse(code)
        except SyntaxError:
            # Syntax failures are handled by the validation/repair path.
            continue
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if not (
                node.name.startswith(_ENTRY_DATA_PREFIXES)
                and node.name.endswith(_ENTRY_DATA_SUFFIX)
            ):
                continue
            if _function_has_return(node):
                continue
            warnings.append(
                f"[{fname}] data entry '{node.name}' has no return statement "
                "— the file is likely truncated; "
                f"`{node.name}(...)` must return a mapping with 'X' "
                "(2-D, T>=64 rows) and 'y_next' (length T)"
            )
    return warnings


def _monitor_ctor_failure(result: ProbeResult) -> bool:
    """P-301: the probe bound ``(config, model, dataset)`` to other parameters.

    B station g7-baseline-p298 (2026-12-06): ``HiddenStateTauKLMonitor`` took
    ``(window, detect_z)``, so the probe passed the model into ``window`` and
    ``int(max(2, window))`` raised ``TypeError``.
    """
    if not str(result.failed_step or "").startswith("monitor:"):
        return False
    trace = next(
        (
            str(step.get("traceback") or "")
            for step in reversed(result.steps)
            if not step.get("ok", True)
        ),
        "",
    )
    return "_construct_monitor" in trace and "__init__" in trace


def repair_issues(result: ProbeResult, target: str) -> str:
    """Build the ``code_repair`` issue text for one probe failure.

    H-1: ``failed_step == "train"`` and ``failed_step == "data_entry"`` each
    have two meanings — no whitelisted entry, and an existing entry that
    raised.  The contract guidance is only valid for the former; otherwise the
    model is told to add a duplicate entry instead of fixing the runtime
    error.  Traceback is appended for both.
    """
    issues = (
        f"Integration probe failed at step "
        f"'{result.failed_step}': {result.error}"
    )
    if _DETACHED_GRAD_RE.search(str(result.error or "")):
        issues += (
            "\n\nGradient-graph defect: the tensor passed to "
            "`torch.autograd.grad(..., inputs=...)` is not on the loss path "
            "(it was detached, or it is a stacked copy built outside the "
            "loss). Do NOT only set `allow_unused=True`; return a tensor the "
            "loss directly consumes, recompute the predictions from the "
            "stacked hidden state (for example "
            "`pred = self.out(h).squeeze(-1)`), or differentiate the per-step "
            "hidden states instead of the stack."
        )
    attr_match = _ATTR_ERROR_RE.search(result.error)
    config_field_error = (
        attr_match is not None and "config" in result.error.lower()
    )
    if result.failed_step == "data_entry":
        if config_field_error:
            # P-260 v1.1 review: a speculative config lookup inside
            # ``get_dataset`` surfaces here; the whitelist text below would
            # tell the model to add an entry that already exists (H-1).
            issues += _config_field_hint(attr_match.group(1))
        elif MISSING_DATA_ENTRY in result.error or not result.error:
            issues += (
                "\n\nNo module-level data entry matched the probe whitelist. "
                f"In {target}, add a module-level `get_dataset(config)` "
                "(or load_dataset/make_dataset/build_dataset) that returns a "
                "Mapping with 'X' (2-D array, T>=64 rows), 'y_next' (length T) "
                "and optional boolean 'cal_mask'/'test_mask'. Keep any existing "
                "class-based pipeline intact; the wrapper may delegate to it. "
                "Also, if no module-level `train_model`/`fit_model`/`train` "
                "exists anywhere, add `train_model(config, dataset)` in the "
                "same file returning a model with `forward()` (or "
                "`(model, history)`); it may delegate to existing Trainer or "
                "model classes. Do not modify main.py."
            )
        # else: an existing data entry raised — keep its own error text (H-1).
    elif result.failed_step == "dataset_none":
        # P-262: a None dataset is usually a truncated data module, not a
        # runtime error inside a complete function.  Name the missing return
        # so the repair round rewrites the whole file instead of guessing.
        issues += (
            "\n\nThe white-listed data entry returned None. "
            "`get_dataset(config)` must return a mapping with 'X' "
            "(2-D, T>=64 rows) and 'y_next' (length T). A None result "
            "usually means the file is truncated — for example the function "
            "stops after computing split fractions and never reaches its "
            "`return`. Complete the function and make sure every path "
            "returns the dataset mapping."
        )
    elif (
        result.failed_step == "dataset_shape"
        and "must be a mapping" in result.error
    ):
        # P-297: generated data modules sometimes return a dataclass instance.
        # The blueprint declares ``get_dataset(config) -> dict`` and every
        # caller indexes ``dataset["X"]``, so the repair must return a plain
        # mapping instead of an object with the same attributes.
        issues += (
            "\n\nThe white-listed data entry returned a non-mapping object. "
            "`get_dataset(config)` must return a plain dict with `'X'` "
            "(2-D, T>=64 rows), `'y_next'` (length T) and optional boolean "
            "`'cal_mask'`/`'test_mask'`. Dataclass/namedtuple instances are "
            "rejected even when they carry those attributes, and downstream "
            "modules read `dataset[\"X\"]`/`dataset[\"y_next\"]`. Keep an "
            "internal dataclass if useful, but convert at the boundary: "
            "`return {\"X\": ds.X, \"y_next\": ds.y_next, ...}`."
        )
    elif (
        result.failed_step == "train"
        and result.error.startswith(MISSING_TRAIN_ENTRY)
    ):
        issues += (
            "\n\nNo module-level training entry matched the probe "
            f"whitelist. In {target}, add `train_model(config, "
            "dataset)` (or fit_model/train) that returns a model with "
            "`forward()` (or `(model, history)`); it may delegate to "
            "existing Trainer or model classes. Do not modify main.py."
        )
    elif result.failed_step == "train" and config_field_error:
        # P-260: generated training code sometimes assumes a config field that
        # config.py never declares.  The default argument in
        # ``dataset.get('X', np.zeros((0, config.data.input_dim)))`` is
        # evaluated eagerly, so the lookup fails even when 'X' exists.
        issues += _config_field_hint(attr_match.group(1))
    elif (
        result.failed_step == "train"
        and "inconsistent input_size" in result.error
    ):
        # P-259: a common generated-model bug is projecting features with
        # Linear(input_dim, hidden_dim) and then feeding the projected tensor
        # to a GRUCell/RNNCell constructed with input_dim.  The traceback
        # alone does not tell the model which of the two dimensions to change.
        issues += (
            "\n\nRecurrent cell input size mismatch. If you project features "
            "with `nn.Linear(input_dim, hidden_dim)`, construct "
            "`nn.GRUCell`/`nn.RNNCell`/`nn.LSTMCell` with `hidden_dim` (the "
            "projected size), not `input_dim`; alternatively pass the raw "
            "input features directly to the cell."
        )
    elif (
        str(result.failed_step or "").startswith("monitor:")
        and "returned an empty array" in result.error
    ):
        # P-261: a monitor that reads extra dataset keys (controls, masks,
        # changepoint metadata) returns [] when those keys are absent.  The
        # probe now uses build_monitor_inputs(...) for both fit and score, but
        # the builder must still derive missing signals from X instead of
        # filling them with zeros.
        issues += (
            "\n\nMonitor score() returned an empty array. It must return a "
            "non-empty 1-D finite array for the test split. Ensure "
            "`build_monitor_inputs(dataset, config=None)` returns every key "
            "your hooks read, using the exact keyword names the hooks accept. "
            "If a key (for example 'controls') is absent from the dataset, "
            "derive it from `dataset['X']` (e.g. a rolling standard deviation) "
            "instead of filling it with zeros; a constant zero series is also "
            "rejected."
        )
    elif (
        str(result.failed_step or "").startswith("monitor:")
        and "is constant" in result.error
    ):
        # P-298: a monitor that walks the test split with
        # ``for i, t in enumerate(test_idx)`` and slices with ``i`` reads the
        # calibration region instead of the test window, so every score is the
        # baseline and the array has std=0 (B station 2026-12-06,
        # HiddenStateTauKLMonitor).  Name the index confusion explicitly.
        issues += (
            "\n\nMonitor score() is constant (std=0) on the test split. Check "
            "any window slice inside the test loop: slicing with the enumerate "
            "counter (`delta_test[i - w + 1 : i + 1]`) reads the calibration "
            "region when `i` restarts at 0, so every KL equals the baseline. "
            "Slice with the absolute time index instead "
            "(`delta_test[t - w + 1 : t + 1]`). Fill 0.0 only for the warm-up "
            "steps and make sure the post-warm-up scores vary."
        )
    elif _monitor_ctor_failure(result):
        # P-301: the monitor's own signature, not its body, broke the probe.
        issues += (
            "\n\nThe monitor constructor received the probe's arguments in the "
            "wrong order. The probe calls `cls(config, model, dataset)` "
            "positionally (or a compatible subset such as `cls(config)`), so "
            "`__init__` must accept that order. Parameters such as `window` or "
            "`detect_z` must be derived from `config` inside `__init__`, never "
            "taken as leading positional arguments."
        )
    elif (
        result.failed_step == "monitors"
        or "monitor contract unmet" in str(result.error or "")
    ):
        # P-391 (S-3): p389 repair round 1 only saw the bare probe error and
        # "Alignment hard failures: core_monitor_missing".  Give the model the
        # concrete runtime contract plus per-class missing reasons.
        missing_info: list[dict[str, str]] = []
        for step in result.steps or []:
            if str(step.get("step") or "") != "monitors":
                continue
            raw_missing = step.get("missing")
            if isinstance(raw_missing, list):
                missing_info = [
                    item for item in raw_missing if isinstance(item, Mapping)
                ]
                break
        expected_names: list[str] = []
        match = re.search(
            r"blueprint declares (.*?) but(?: missing:| none)",
            str(result.error or ""),
        )
        if match:
            expected_names = [
                part.strip()
                for part in match.group(1).split(",")
                if part.strip()
            ]
        issues += "\n\n" + monitor_contract_issue_text(
            expected_names, missing_info,
        )
    if "cannot reshape array of size 1 into shape" in result.error:
        # P-291 / D-291-2: `np.log(np.expm1(2.0)).reshape(hidden_dim)` treats a
        # scalar as if it were a vector.  Name the broadcast form explicitly so
        # the repair does not just move the failing reshape around.
        issues += (
            "\n\nScalar broadcast error: an expression that yields a single "
            "value (size 1) is reshaped to a vector. Initialise one value per "
            "unit instead, e.g. `np.full(dim, np.log(np.expm1(target_tau)), "
            "dtype=np.float32)` or `np.log(np.expm1(np.full(dim, "
            "target_tau)))`; never call `.reshape(dim)` on a scalar "
            "expression."
        )
    traceback_text = next(
        (
            step.get("traceback", "")
            for step in reversed(result.steps)
            if not step.get("ok", True)
        ),
        "",
    )
    if traceback_text:
        issues += "\n\n" + traceback_text
    return issues


def repair_issues_for_target(result: ProbeResult, target: str) -> str:
    """P-300: issue text for one target when the probe reported many failures.

    The probe now collects every monitor failure in one run; each repair
    request still targets one file, so the issue text must describe that
    file's failure (step, error, traceback) instead of the first one.
    """
    matches = [
        item for item in (result.failures or [])
        if target in (item.get("files") or [])
    ]
    if not matches:
        return repair_issues(result, target)
    first = matches[0]
    step = str(first.get("step") or result.failed_step or "")
    sub = replace(
        result,
        failed_step=step,
        error=str(first.get("error") or ""),
        files=[target],
        steps=[
            item for item in result.steps
            if str(item.get("step")) == step
        ],
    )
    return repair_issues(sub, target)


def repair_issues_all(result: ProbeResult, targets: list[str]) -> str:
    """P-300: issue text for every target, joined for logs and diagnostics."""
    return "\n\n".join(
        f"### {name}\n{repair_issues_for_target(result, name)}"
        for name in targets
    )


# P-391 (S-2): one definition of the monitor runtime contract shared by the
# probe script (via ``_PROBE_CONTRACT_HEADER``), alignment and diagnostics.
MONITOR_CALIBRATION_HOOKS: tuple[str, ...] = ("fit_calibration", "fit")


def monitor_contract_issue_text(
    expected_monitors: list[str] | None = None,
    missing: list[dict[str, str]] | None = None,
) -> str:
    """P-391 (S-3): actionable checklist for a monitor contract failure."""
    lines = [
        "monitor contract is unmet.",
    ]
    names = [str(name) for name in (expected_monitors or []) if str(name).strip()]
    if names:
        lines.append("Blueprint declares monitors: " + ", ".join(names) + ".")
    lines.extend([
        "Required runtime contract for EVERY concrete monitor class:",
        "- Keep existing class names and update()/detect()/reset() APIs unchanged.",
        "- Define score(self, ...) returning a non-empty, finite, non-constant "
        "1-D float array over the test split (one score per test step).",
        "- Define fit_calibration(self, ...) (or fit(self, ...)) called on the "
        "calibration split; it may store thresholds/parameters and return self "
        "or None.",
        "- Constructor must remain compatible with (config, model, dataset) by "
        "name or a valid subset (tuning-only/no-arg fallbacks are accepted).",
        "- Keep a module-level build_monitor_inputs(dataset, config=None) -> dict "
        "if monitor hooks are used (returns kwargs for fit/score).",
        "Do not remove classes or wrap monitor output in model/tensor objects; "
        "return plain floats.",
    ])
    missing_items = [
        item for item in (missing or [])
        if isinstance(item, Mapping) and item.get("name")
    ]
    if missing_items:
        detail = ", ".join(
            f"{item.get('name')}({item.get('reason') or 'unmet'})"
            for item in missing_items
        )
        lines.append("Missing per class: " + detail + ".")
    return "\n".join(lines)


def _monitor_stub_body(body: list[ast.stmt]) -> bool:
    """P-391 (S-2): static twin of the probe's ``_is_stub_body``."""
    meaningful: list[ast.stmt] = []
    for index, node in enumerate(body or []):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            value = node.value.value
            if index == 0 and isinstance(value, str):
                continue
            if value is Ellipsis:
                meaningful.append(node)
                continue
        meaningful.append(node)
    if not meaningful:
        return True
    for node in meaningful:
        if isinstance(node, (ast.Raise, ast.Pass)):
            continue
        if (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and node.value.value is Ellipsis
        ):
            continue
        return False
    return True


def _method_bases(node: ast.ClassDef) -> list[str]:
    bases: list[str] = []
    for base in node.bases:
        if isinstance(base, ast.Name):
            bases.append(base.id)
        elif isinstance(base, ast.Attribute):
            bases.append(base.attr)
    return bases


def monitor_contract_status(
    files: Mapping[str, str],
    expected_monitors: list[str] | None = None,
) -> list[dict[str, str]]:
    """P-391 (S-2): pure-AST monitor contract status per declared class.

    Mirrors the probe semantics: a concrete monitor must expose a callable
    non-stub ``score`` and ``fit_calibration``/``fit`` (may be inherited from a
    project base class); local stub overrides are rejected (P-294).  Returns
    ``[{"name", "file", "reason"}]`` with reason in
    ``ok|missing_class|missing_score|missing_fit|stub``.
    """
    classes: dict[str, dict[str, object]] = {}
    for fname, code in (files or {}).items():
        name = str(fname)
        if not name.endswith(".py") or name.endswith("/main.py") or name == "main.py":
            continue
        if not isinstance(code, str):
            continue
        try:
            tree = ast.parse(code)
        except (SyntaxError, ValueError):
            continue
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            methods = {
                item.name: item for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            classes[node.name] = {
                "file": name,
                "methods": methods,
                "bases": _method_bases(node),
            }

    def _resolve(cls_name: str, method: str, seen: set[str]) -> ast.AST | None:
        info = classes.get(cls_name)
        if not info or cls_name in seen:
            return None
        seen.add(cls_name)
        methods = info["methods"]
        assert isinstance(methods, dict)
        if method in methods:
            return methods[method]
        for base in info["bases"]:
            found = _resolve(str(base), method, seen)
            if found is not None:
                return found
        return None

    def _status_for(cls_name: str) -> tuple[str, str]:
        info = classes.get(cls_name)
        if not info:
            return "missing_class", ""
        methods = info["methods"]
        assert isinstance(methods, dict)
        local_hooks = [
            methods[hook] for hook in MONITOR_CALIBRATION_HOOKS + ("score",)
            if hook in methods
        ]
        if any(
            _monitor_stub_body(list(getattr(node, "body", []) or []))
            for node in local_hooks
        ):
            return "stub", str(info["file"])
        score_node = _resolve(cls_name, "score", set())
        if score_node is None:
            return "missing_score", str(info["file"])
        if _monitor_stub_body(list(getattr(score_node, "body", []) or [])):
            return "stub", str(info["file"])
        fit_nodes = [
            node for node in (
                _resolve(cls_name, hook, set())
                for hook in MONITOR_CALIBRATION_HOOKS
            )
            if node is not None
        ]
        if not fit_nodes:
            return "missing_fit", str(info["file"])
        if all(
            _monitor_stub_body(list(getattr(node, "body", []) or []))
            for node in fit_nodes
        ):
            return "stub", str(info["file"])
        return "ok", str(info["file"])

    expected = [str(name) for name in (expected_monitors or []) if str(name).strip()]
    if not expected:
        expected = sorted(
            name for name in classes
            if name.endswith("Monitor") and not name.startswith("Base")
        )
    rows: list[dict[str, str]] = []
    for name in expected:
        reason, file_name = _status_for(name)
        rows.append({"name": name, "reason": reason, "file": file_name})
    return rows


# P-396 (S-1): discover config classes declared with blueprint names such as
# ``ExperimentConfig`` instead of only ``Config``.  False restores the exact
# pre-P-396 lookup (``Config`` only) with no extra instantiation attempts.
PROBE_CONFIG_DISCOVERY_ENABLED = True

_PROBE_CONTRACT_HEADER = (
    "# P-284: generated from researchclaw.pipeline.contract_registry\n"
    f"DATA_PREFIXES = {tuple(DATA_ENTRY_PREFIXES)!r}\n"
    f"DATA_SUFFIX = {DATA_ENTRY_SUFFIX!r}\n"
    f"TRAIN_NAMES = {tuple(TRAIN_ENTRY_NAMES)!r}\n"
    f"MONITOR_HOOKS = {MONITOR_CALIBRATION_HOOKS!r}\n"
    "MONITOR_DISCOVERY_STRICT = True\n"
    f"PROBE_CONFIG_DISCOVERY_ENABLED = {PROBE_CONFIG_DISCOVERY_ENABLED!r}\n"
)

PROBE_SCRIPT = _PROBE_CONTRACT_HEADER + r'''import argparse
import ast
import importlib
import inspect
import json
import subprocess
import sys
import time
import traceback
from pathlib import Path

sys.dont_write_bytecode = True

# P-271: markers emitted by the generated harness when a call fell back.
ENTRYPOINT_FALLBACK_MARKERS = (
    "WARN: train_model:",
    "WARN: fit_calibration:",
    "WARN: score:",
)
ENTRYPOINT_TIMEOUT_SEC = 120
REDUCED = {
    "model_epochs": 2,
    "num_samples": 256,
    "seq_len": 16,
    "window_len": 8,
    "kl_mc_samples": 128,
    "adjoint_mc_samples": 2,
    "batch_size": 32,
}


def _elapsed(started):
    return round(time.time() - started, 4)


def _result(ok, failed_step, steps, error, files, started, failures=None):
    return {
        "ok": ok,
        "failed_step": failed_step,
        "error": error or "",
        "steps": steps,
        "files": files or [],
        "failures": failures or [],
        "elapsed_sec": round(time.time() - started, 3),
    }


def _step(steps, name, started):
    steps.append({"step": name, "ok": True, "elapsed_sec": _elapsed(started)})
    return steps[-1]


def _fail(steps, name, started, exc):
    steps.append({
        "step": name,
        "ok": False,
        "error": f"{type(exc).__name__}: {exc}",
        "traceback": "".join(
            traceback.format_exception(type(exc), exc, exc.__traceback__)
        ),
        "elapsed_sec": _elapsed(started),
    })
    return steps[-1]


def _module_file(obj):
    module = getattr(obj, "__module__", None)
    if module and module not in ("__main__", "builtins"):
        return module + ".py"
    return None


def _positional_count(fn):
    """Return (positional params, has_varargs) using inspect.signature."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return 0, False
    count = 0
    varargs = False
    for param in sig.parameters.values():
        if param.kind in (param.POSITIONAL_ONLY, param.POSITIONAL_OR_KEYWORD):
            count += 1
        elif param.kind is param.VAR_POSITIONAL:
            varargs = True
    return count, varargs


def _signature_text(fn):
    """Best-effort signature for contract violation messages (P-279)."""
    try:
        return str(inspect.signature(fn))
    except (TypeError, ValueError):
        return "unknown"


def _call_train(fn, config, ds):
    """Call the training entry by parameter names, then by position.

    The blueprint contract is ``train_model(config, dataset)``.  Generated
    code sometimes uses aliases (``cfg``/``ds``) or names the parameters in a
    different order; binding by name handles those without guessing.  When the
    real signature cannot accept that shape, fall back to the historical
    positional calls so legacy one-argument entries keep working.
    """
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return fn(config, ds)
    kwargs = {}
    for name, param in sig.parameters.items():
        if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            continue
        lowered = name.lower()
        if lowered in ("config", "cfg", "settings", "conf", "configuration"):
            kwargs[name] = config
        elif lowered in ("dataset", "data", "ds", "datasets", "data_bundle"):
            kwargs[name] = ds
    try:
        sig.bind(**kwargs)
    except TypeError:
        pass
    else:
        return fn(**kwargs)
    count, varargs = _positional_count(fn)
    if count >= 2 or varargs:
        return fn(config, ds)
    if count == 1:
        return fn(ds)
    return fn()


def _load_modules(project):
    sys.path.insert(0, str(project))
    modules = {}
    for path in sorted(project.glob("*.py")):
        if path.name == "main.py":
            continue
        try:
            modules[path.stem] = importlib.import_module(path.stem)
        except Exception as exc:
            modules[path.stem] = exc
    return modules


_CONFIG_MODULE_STEMS = ("config", "configs", "settings", "configuration")


def _try_instantiate_config(cls):
    if not isinstance(cls, type):
        return None
    if issubclass(cls, BaseException) or inspect.isabstract(cls):
        return None
    try:
        return cls()
    except Exception:
        return None


def _find_config(modules):
    if not PROBE_CONFIG_DISCOVERY_ENABLED:
        for module in modules.values():
            if isinstance(module, Exception):
                continue
            cls = getattr(module, "Config", None)
            if isinstance(cls, type):
                try:
                    return cls()
                except Exception:
                    continue
        return None

    ordered = sorted(
        modules.items(),
        key=lambda item: (
            0 if Path(item[0]).stem in _CONFIG_MODULE_STEMS else 1,
            item[0],
        ),
    )
    # Preserve the legacy priority: any class literally named ``Config`` wins.
    for _name, module in ordered:
        if isinstance(module, Exception):
            continue
        cls = getattr(module, "Config", None)
        instance = _try_instantiate_config(cls)
        if instance is not None:
            return instance
    # P-396: blueprint-declared names such as ``ExperimentConfig``.
    for _name, module in ordered:
        if isinstance(module, Exception):
            continue
        for attr_name in sorted(vars(module)):
            if attr_name == "Config" or not attr_name.endswith("Config"):
                continue
            instance = _try_instantiate_config(getattr(module, attr_name, None))
            if instance is not None:
                return instance
    return None


class _ProbeConfig:
    """Copy of the project config with a reduced workload."""

    def __init__(self, base):
        if base is not None:
            # P-244 (H-9): a __slots__ config has no __dict__; fall back to the
            # reduced attributes instead of crashing the probe subprocess.
            try:
                attrs = vars(base).items()
            except TypeError:
                attrs = ()
            for key, value in attrs:
                setattr(self, key, value)
        for key, value in REDUCED.items():
            setattr(self, key, value)


def _call_dataset(modules, config):
    last_error = None
    for module in modules.values():
        if isinstance(module, Exception):
            continue
        module_vars = vars(module)
        # P-393 (S-2): the canonical get_dataset is preferred when present;
        # a broken canonical entry is reported as the failure instead of being
        # silently masked by a legacy load_dataset returning a loader mapping.
        canonical = module_vars.get("get_dataset")
        if callable(canonical):
            canonical_count, canonical_varargs = _positional_count(canonical)
            try:
                if canonical_count >= 1 or canonical_varargs:
                    return "get_dataset", canonical(config), canonical, None
                return "get_dataset", canonical(), canonical, None
            except Exception as exc:
                return (
                    None, None, canonical,
                    f"get_dataset: {type(exc).__name__}: {exc}",
                )
        for attr, fn in module_vars.items():
            if not callable(fn):
                continue
            if not (attr.startswith(DATA_PREFIXES) and attr.endswith(DATA_SUFFIX)):
                continue
            count, varargs = _positional_count(fn)
            try:
                if count >= 1 or varargs:
                    return attr, fn(config), fn, None
                return attr, fn(), fn, None
            except Exception as exc:
                last_error = f"{attr}: {type(exc).__name__}: {exc}"
                continue
    return None, None, None, last_error


def _normalize_dataset(dataset):
    if isinstance(dataset, dict):
        return dataset
    if isinstance(dataset, (tuple, list)) and len(dataset) >= 2:
        return {"X": dataset[0], "y_next": dataset[1]}
    return dataset


def _check_shapes(dataset, min_samples):
    import numpy as np

    ds = _normalize_dataset(dataset)
    if not isinstance(ds, dict):
        raise AssertionError(
            "dataset must be a mapping, got " + type(ds).__name__
        )
    if "X" not in ds:
        raise AssertionError("dataset has no 'X' key")
    X = np.asarray(ds["X"])
    if X.ndim != 2:
        raise AssertionError(f"X must be 2-D, got shape {X.shape}")
    T = X.shape[0]
    if T < min_samples:
        raise AssertionError(f"X has T={T} < min_samples={min_samples}")
    if not np.isfinite(X).all():
        raise AssertionError("X contains non-finite values")
    if "y_next" in ds:
        y = np.asarray(ds["y_next"])
        if len(y) != T:
            raise AssertionError(f"len(y_next)={len(y)} != T={T}")
    for key in ("cal_mask", "test_mask"):
        if key in ds:
            mask = np.asarray(ds[key], dtype=bool)
            if len(mask) != T:
                raise AssertionError(f"{key} length {len(mask)} != T={T}")
            if not mask.any():
                raise AssertionError(f"{key} is empty")
    return ds


def _dataset_truth(ds):
    """P-381: dataset-level truth summary for the Stage 10 E-3 check.

    Reports only small plain metadata: declared changepoints and the closed
    ``[first, last]`` index range of ``cal_mask`` / ``test_mask``.  It lets
    ``evaluate_blueprint`` verify "calibration contains a changepoint" and
    the split ranges against the data the generated code really returns.
    """
    import numpy as np

    truth = {}
    try:
        for key in ("changepoints", "change_points", "true_changepoints"):
            if key in ds:
                values = []
                for item in np.asarray(ds[key]).reshape(-1):
                    try:
                        values.append(int(item))
                    except (TypeError, ValueError):
                        continue
                if values:
                    truth["changepoints"] = sorted(set(values))
                    break
        for key in ("cal_mask", "test_mask"):
            if key in ds:
                idx = np.flatnonzero(np.asarray(ds[key], dtype=bool))
                if idx.size:
                    truth[key] = [int(idx[0]), int(idx[-1])]
    except Exception:
        return truth
    return truth


def _find_train(modules):
    for candidate in TRAIN_NAMES:
        for module in modules.values():
            if isinstance(module, Exception):
                continue
            fn = getattr(module, candidate, None)
            if callable(fn):
                return candidate, fn
    return None, None


def _is_stub_body(body):
    """True when a method body is only raise/pass/Ellipsis (docstring allowed)."""
    meaningful = []
    for index, node in enumerate(body):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            value = node.value.value
            if index == 0 and isinstance(value, str):
                continue
            if value is Ellipsis:
                meaningful.append(node)
                continue
        meaningful.append(node)
    if not meaningful:
        return True
    for node in meaningful:
        if isinstance(node, (ast.Raise, ast.Pass)):
            continue
        if (isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Constant)
                and node.value.value is Ellipsis):
            continue
        return False
    return True


class _ConstructorMismatch(Exception):
    """No documented monitor-constructor shape binds to the class signature."""


def _construct_monitor(cls, config, ds, model):
    """P-264/P-265: instantiate a monitor with the documented values.

    Generated monitors inherit either ``DriftMonitor(config, model, dataset)``
    or ``BaseDriftMonitor(model, config)``, while older modules only take
    ``(config)``.  P-265 maps values by *parameter name* first, so a
    model-first constructor such as ``(model, config)`` receives the model
    instead of the config.  Positional candidates remain as a fallback.
    """
    try:
        sig = inspect.signature(cls)
    except (TypeError, ValueError):
        for args in ((config, model, ds), (model, config), (config,)):
            try:
                return cls(*args)
            except TypeError:
                continue
        raise _ConstructorMismatch(
            f"{cls.__name__} constructor must accept "
            "(config, model, dataset), a compatible subset, or no arguments"
        )

    kwargs = {}
    for name, param in sig.parameters.items():
        if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            continue
        low = name.lower()
        if "config" in low or low == "cfg":
            kwargs[name] = config
        elif "model" in low or low in ("net", "network", "lnn"):
            kwargs[name] = model
        elif "data" in low or low in ("dataset", "ds"):
            kwargs[name] = ds
    if kwargs:
        try:
            sig.bind(**kwargs)
        except TypeError:
            pass
        else:
            try:
                return cls(**kwargs)
            except TypeError:
                pass

    # P-323: a tuning-only constructor (``window``/``tau``/...) has no
    # documented config/model/dataset parameter.  Positional guessing used to
    # pass the probe config into the first slot (p321: ``int(_ProbeConfig)``),
    # so try the no-argument form before falling back to positions.
    try:
        sig.bind()
    except TypeError:
        pass
    else:
        try:
            return cls()
        except TypeError:
            pass

    candidates = (
        (config, model, ds),
        (config, ds, model),
        (model, config, ds),
        (model, config),
        (config, model),
        (config, ds),
        (config,),
    )
    last_error: TypeError | None = None
    for args in candidates:
        try:
            sig.bind(*args)
        except TypeError:
            continue
        try:
            return cls(*args)
        except TypeError as exc:
            # A signature-compatible call can still fail inside __init__
            # (p321: int(config)); try the next shorter candidate instead.
            last_error = exc
            continue
    detail = f"; last constructor error: {last_error}" if last_error else ""
    raise _ConstructorMismatch(
        f"{cls.__name__} constructor must accept (config, model, dataset), "
        f"a compatible subset, or no arguments; signature is {sig}{detail}"
    )


def _monitor_classes_legacy(project, modules):
    """P-294 legacy discovery (used when MONITOR_DISCOVERY_STRICT is off)."""
    found = {}
    for path in sorted(project.glob("*.py")):
        if path.name == "main.py":
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, OSError):
            continue
        module = modules.get(path.stem)
        if module is None or isinstance(module, Exception):
            continue
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            methods = {
                item.name: item for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            # P-294: the fit entry point may live on a base class (generated
            # monitors inherit ``fit`` from BaseDriftMonitor) and may be named
            # either ``fit_calibration`` or ``fit``.
            if "score" not in methods:
                continue
            cls = getattr(module, node.name, None)
            if not isinstance(cls, type):
                continue
            if not callable(getattr(cls, "score", None)):
                continue
            fit_hook = getattr(cls, "fit_calibration", None) or getattr(
                cls, "fit", None
            )
            if not callable(fit_hook):
                continue
            local = [
                methods[name]
                for name in MONITOR_HOOKS + ("score",)
                if name in methods
            ]
            if any(_is_stub_body(item.body) for item in local):
                continue
            found[node.name] = cls
    parents = set()
    for cls in found.values():
        for base in cls.__mro__[1:]:
            parents.add(base.__name__)
    return {name: cls for name, cls in found.items() if name not in parents}


def _discover_monitor_classes(project, modules, expected_monitors=None):
    """P-391 (S-2): discover monitors + per-declared-class contract status.

    Accepts ``score`` inherited from a project base class (structural
    protocol; local stub overrides remain rejected per P-294) and checks every
    blueprint-declared class, returning concrete reasons for missing classes /
    missing ``score`` / missing calibration hook / stubs.
    """
    expected = [
        str(name) for name in (expected_monitors or []) if str(name).strip()
    ]
    if not MONITOR_DISCOVERY_STRICT:
        legacy = _monitor_classes_legacy(project, modules)
        return legacy, {}, []

    status = {
        name: {"name": name, "reason": "missing_class", "file": ""}
        for name in expected
    }
    raw_found = {}
    for path in sorted(project.glob("*.py")):
        if path.name == "main.py":
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, OSError):
            continue
        module = modules.get(path.stem)
        if module is None or isinstance(module, Exception):
            continue
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            methods = {
                item.name: item for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            cls = getattr(module, node.name, None)
            if not isinstance(cls, type):
                if node.name in status:
                    status[node.name] = {
                        "name": node.name, "reason": "missing_class",
                        "file": path.name,
                    }
                continue
            local_hooks = [
                methods[name] for name in MONITOR_HOOKS + ("score",)
                if name in methods
            ]
            local_stub = any(_is_stub_body(item.body) for item in local_hooks)
            score_callable = callable(getattr(cls, "score", None))
            fit_callable = any(
                callable(getattr(cls, hook, None)) for hook in MONITOR_HOOKS
            )
            if local_stub:
                reason = "stub"
            elif not score_callable:
                reason = "missing_score"
            elif not fit_callable:
                reason = "missing_fit"
            else:
                reason = "ok"
            if node.name in status:
                status[node.name] = {
                    "name": node.name, "reason": reason, "file": path.name,
                }
            if reason == "ok":
                raw_found[node.name] = cls
    parents = set()
    for cls in raw_found.values():
        for base in cls.__mro__[1:]:
            parents.add(base.__name__)
    found = {
        name: cls for name, cls in raw_found.items() if name not in parents
    }
    missing = [status[name] for name in expected if status[name]["reason"] != "ok"]
    return found, status, missing


def _monitor_classes(project, modules):
    """Compatibility wrapper (P-294 signature): runnable monitor classes."""
    found, _, _ = _discover_monitor_classes(project, modules, None)
    return found


def _class_files(project, names):
    """Return the project files that define any of ``names`` (P-294)."""
    wanted = set(names)
    files = []
    for path in sorted(project.glob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, OSError):
            continue
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name in wanted:
                files.append(path.name)
                break
    return files


def _fit_hook(monitor):
    """Return the monitor's calibration entry point (P-294)."""
    hook = getattr(monitor, "fit_calibration", None)
    if callable(hook):
        return hook
    hook = getattr(monitor, "fit", None)
    if callable(hook):
        return hook
    raise AttributeError("monitor exposes neither fit_calibration() nor fit()")


def _check_scores(name, scores, *, repeat=False):
    import numpy as np

    arr = np.asarray(scores, dtype=float).ravel()
    if arr.size == 0:
        raise AssertionError(f"{name}.score() returned an empty array")
    if not np.isfinite(arr).all():
        raise AssertionError(f"{name}.score() returned non-finite values")
    std = float(np.std(arr))
    if std == 0.0:
        # P-250 (W4): v2 re-samples the same monitor within one probe run;
        # a second constant sample upgrades the message to "on repeat".
        message = f"{name}.score() is constant (std=0)"
        if repeat:
            message += " on repeat sample"
        raise AssertionError(message)
    return {
        "n": int(arr.size),
        "min": float(arr.min()),
        "max": float(arr.max()),
        "std": std,
    }


_DATASET_PARAM_NAMES = {"dataset", "datasets", "ds", "data"}


def _call_method(fn, model, ds, history):
    """Call a monitor hook by declared parameter names (P-345).

    Generated monitors use ``(model, dataset, history=None)``, while the
    P-241 replay also accepted narrower shapes such as ``(dataset)``.  Arity
    alone is ambiguous: p344's ``OutputVolatilityMonitor.fit_calibration``
    declares ``(dataset, model)`` and received ``(model, dataset)``, so the
    monitor called ``model.get(...)``.  Bind by the first parameter name and
    fall back to arity when the signature cannot be inspected.
    """
    count, varargs = _positional_count(fn)
    if varargs:
        args = [model, ds]
        if history is not None:
            args.append(history)
        return fn(*args)
    names = []
    try:
        sig = inspect.signature(fn)
        names = [
            param.name
            for param in sig.parameters.values()
            if param.kind in (param.POSITIONAL_ONLY, param.POSITIONAL_OR_KEYWORD)
        ]
    except (TypeError, ValueError):
        names = []
    first = names[0].lower() if names else ""
    if first in _DATASET_PARAM_NAMES:
        args = [ds]
        if count >= 2:
            args.append(model)
        if history is not None and count >= 3:
            args.append(history)
        return fn(*args)
    if history is not None and count >= 3:
        return fn(model, ds, history)
    if count >= 2:
        return fn(model, ds)
    if count == 1:
        return fn(ds)
    return fn()


def _call_builder(builder, config, ds, model):
    """Call ``build_monitor_inputs`` using its declared parameter order.

    P-261: the documented contract is ``(dataset, config=None)``, but older
    generated modules used ``(config, dataset)``.  The previous probe always
    called ``(config, ds, model)``, so every builder raised TypeError and the
    monitor fell back to the raw dataset.  Bind candidate argument lists
    against the real signature and pick the first one that fits.
    """
    try:
        sig = inspect.signature(builder)
    except (TypeError, ValueError):
        return None
    params = list(sig.parameters.values())
    first = params[0].name.lower() if params else ""
    if "config" in first or first == "cfg":
        candidates = [(config, ds), (config, ds, model), (config,)]
    else:
        candidates = [(ds, config), (ds,), (config, ds), (config, ds, model)]
    for args in candidates:
        try:
            sig.bind(*args)
        except TypeError:
            continue
        try:
            return builder(*args)
        except Exception:
            continue
    return None


def _call_hook(fn, inputs, model, ds, history):
    """Call a monitor hook with builder kwargs when its signature accepts them.

    ``build_monitor_inputs`` is documented to return hook keyword arguments.
    A generated monitor may instead expose ``score(model, dataset)``; in that
    case merge the builder keys into the dataset and use the positional path.
    A hook that names only a subset of the builder keys receives that subset.
    """
    if isinstance(inputs, dict) and inputs:
        try:
            sig = inspect.signature(fn)
        except (TypeError, ValueError):
            sig = None
        if sig is not None:
            accepted = {
                name for name, param in sig.parameters.items()
                if param.kind in (
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                    inspect.Parameter.KEYWORD_ONLY,
                )
            }
            subset = {key: value for key, value in inputs.items() if key in accepted}
            if subset:
                try:
                    sig.bind(**subset)
                except TypeError:
                    pass
                else:
                    return fn(**subset)
        merged = dict(ds)
        merged.update(inputs)
        return _call_method(fn, model, merged, history)
    return _call_method(fn, model, ds, history)


def _monitor_inputs(modules, config, ds, model, cls):
    """Merge builders, letting the module that defines the monitor win.

    Several generated modules expose a generic ``build_monitor_inputs``; the
    config module often returns zero-filled placeholders.  Merge the others
    first and the monitor's own module last so its derived keys (for example a
    non-constant ``controls`` series) are not overwritten.
    """
    target = _module_file(cls) or ""
    if target.endswith(".py"):
        target = target[:-3]
    ordered = []
    target_builder = None
    for name, module in modules.items():
        if isinstance(module, Exception):
            continue
        builder = getattr(module, "build_monitor_inputs", None)
        if not callable(builder):
            continue
        if name == target:
            target_builder = builder
        else:
            ordered.append(builder)
    if target_builder is not None:
        ordered.append(target_builder)
    merged = {}
    for builder in ordered:
        inputs = _call_builder(builder, config, ds, model)
        if isinstance(inputs, dict):
            merged.update(inputs)
    return merged or None


def _data_candidates(project, modules):
    """Files that may host a missing data entry (D-12 fail-with-repair)."""
    preferred = []
    others = []
    for path in sorted(project.glob("*.py")):
        if path.name == "main.py":
            continue
        module = modules.get(path.stem)
        if module is None or isinstance(module, Exception):
            continue
        if path.stem in (
            "data", "dataset", "datasets", "feature", "features",
            "pipeline", "data_pipeline",
        ):
            preferred.append(path.name)
        else:
            others.append(path.name)
    return preferred or others


def _train_candidates(project, modules):
    """Files that may host a missing training entry (D-5 fail-with-repair)."""
    preferred = []
    others = []
    for path in sorted(project.glob("*.py")):
        if path.name == "main.py":
            continue
        module = modules.get(path.stem)
        if module is None or isinstance(module, Exception):
            continue
        if path.stem in ("training", "train", "models", "model", "fit"):
            preferred.append(path.name)
            continue
        if any(
            isinstance(value, type)
            and (
                callable(getattr(value, "forward", None))
                or callable(getattr(value, "train", None))
            )
            for value in vars(module).values()
        ):
            preferred.append(path.name)
        else:
            others.append(path.name)
    return preferred or others


def _run_entrypoint(project, steps):
    """P-271: run ``main.py`` once and reject silent harness fallbacks.

    Per-step probe checks treat every contract in isolation; the real entry
    can still call modules with the wrong arity and silently fall back (b18:
    three monitors all scored 0.5).  A timeout is not judged — Stage 12 has a
    larger budget — but a non-zero exit or a fallback warning is a hard fail.
    """
    main_py = Path(project) / "main.py"
    if not main_py.is_file():
        steps.append({
            "step": "entrypoint", "ok": True, "note": "main.py missing",
            "elapsed_sec": 0.0,
        })
        return True, ""
    started = time.time()
    try:
        proc = subprocess.run(
            [sys.executable, "-B", "main.py"],
            cwd=str(project),
            capture_output=True,
            text=True,
            timeout=ENTRYPOINT_TIMEOUT_SEC,
        )
    except subprocess.TimeoutExpired:
        steps.append({
            "step": "entrypoint", "ok": True,
            "note": f"timed out after {ENTRYPOINT_TIMEOUT_SEC}s (not judged)",
            "elapsed_sec": _elapsed(started),
        })
        return True, ""

    stderr = proc.stderr or ""
    hits = [marker for marker in ENTRYPOINT_FALLBACK_MARKERS if marker in stderr]
    if proc.returncode != 0:
        tail = (stderr + "\n" + (proc.stdout or "")).strip()[-400:]
        steps.append({
            "step": "entrypoint", "ok": False,
            "error": f"exit {proc.returncode}: {tail}",
            "elapsed_sec": _elapsed(started),
        })
        return False, f"main.py exited {proc.returncode}: {tail}"
    if hits:
        steps.append({
            "step": "entrypoint", "ok": False,
            "error": "fallback warnings: " + ", ".join(hits),
            "elapsed_sec": _elapsed(started),
        })
        return False, "main.py emitted fallback warnings: " + ", ".join(hits)
    steps.append({
        "step": "entrypoint", "ok": True, "elapsed_sec": _elapsed(started),
    })
    return True, ""


def run(project, min_samples, layers="v1", expected_monitors=None):
    started_all = time.time()
    steps = []
    modules = _load_modules(project)

    import_failure = next(
        ((name, exc) for name, exc in modules.items()
         if isinstance(exc, Exception)),
        None,
    )
    if import_failure is not None:
        name, exc = import_failure
        _fail(steps, "import:" + name, started_all, exc)
        return _result(
            False, "import_modules", steps,
            f"{name}: {type(exc).__name__}: {exc}",
            [name + ".py"], started_all,
        )
    _step(steps, "import_modules", started_all)

    config = _ProbeConfig(_find_config(modules))

    started = time.time()
    data_name, dataset, data_fn, data_error = _call_dataset(modules, config)
    if data_name is None:
        message = data_error or "no white-listed data entry found"
        steps.append({
            "step": "data_entry",
            "ok": False,
            "error": message,
            "elapsed_sec": _elapsed(started),
        })
        return _result(
            False, "data_entry", steps, message,
            _data_candidates(project, modules), started_all,
        )
    if dataset is None:
        steps.append({
            "step": "dataset_none",
            "ok": False,
            "error": "dataset is None",
            "elapsed_sec": _elapsed(started),
        })
        files = [f for f in (_module_file(data_fn),) if f]
        return _result(
            False, "dataset_none", steps, "dataset is None", files, started_all
        )
    _step(steps, "data:" + data_name, started)

    started = time.time()
    try:
        ds = _check_shapes(dataset, min_samples)
    except Exception as exc:
        _fail(steps, "dataset_shape", started, exc)
        files = [f for f in (_module_file(data_fn),) if f]
        return _result(
            False, "dataset_shape", steps,
            f"{type(exc).__name__}: {exc}", files, started_all,
        )
    _step(steps, "dataset_shape", started)
    _truth = _dataset_truth(ds)
    if _truth:
        steps[-1]["truth"] = _truth

    started = time.time()
    train_fn = None
    train_name, train_fn = _find_train(modules)
    if train_name is None:
        message = "no white-listed training entry found"
        steps.append({
            "step": "train",
            "ok": False,
            "error": message,
            "elapsed_sec": _elapsed(started),
        })
        return _result(
            False, "train", steps, message,
            _train_candidates(project, modules), started_all,
        )
    try:
        trained = _call_train(train_fn, config, ds)
        if isinstance(trained, (tuple, list)) and len(trained) >= 2:
            model, history = trained[0], trained[1]
        elif isinstance(trained, (tuple, list)):
            model, history = trained[0], None
        else:
            model, history = trained, None
        if not callable(getattr(model, "forward", None)):
            raise AssertionError("trained model has no forward()")
    except Exception as exc:
        message = (
            f"{type(exc).__name__}: {exc} (train entry signature "
            f"{_signature_text(train_fn)}; contract requires (config, dataset))"
        )
        steps.append({
            "step": "train",
            "ok": False,
            "error": message,
            "traceback": "".join(
                traceback.format_exception(type(exc), exc, exc.__traceback__)
            ),
            "elapsed_sec": _elapsed(started),
        })
        files = [f for f in (_module_file(train_fn),) if f]
        if not files and (project / "models.py").is_file():
            files = ["models.py"]
        return _result(False, "train", steps, message, files, started_all)
    _step(steps, "train:" + train_name, started)

    monitors, _monitor_status, monitor_missing = _discover_monitor_classes(
        project, modules, expected_monitors,
    )
    expected = [name for name in (expected_monitors or []) if name]
    # P-391 (S-2): every blueprint-declared concrete monitor must satisfy the
    # runtime contract; partial coverage used to be silently skipped.
    if expected and monitor_missing:
        expected_text = ", ".join(expected[:7])
        missing_text = ", ".join(
            f"{item['name']}({item['reason']})" for item in monitor_missing
        )
        message = (
            "monitor contract unmet: blueprint declares "
            f"{expected_text} but missing: {missing_text}"
        )
        steps.append({
            "step": "monitors",
            "ok": False,
            "error": message,
            "missing": monitor_missing,
            "elapsed_sec": 0.0,
        })
        files = _class_files(project, expected)
        if not files:
            files = _class_files(project, list(monitors))
        if not files and (project / "monitors.py").is_file():
            files = ["monitors.py"]
        return _result(False, "monitors", steps, message, files, started_all)
    if not monitors:
        # P-294: the blueprint naming monitor classes makes the monitor step
        # mandatory; a vacuous skip is a false pass.
        if expected:
            expected_text = ", ".join(expected[:5])
            message = (
                "monitor contract unmet: blueprint declares "
                f"{expected_text} but none expose score() with "
                "fit()/fit_calibration()"
            )
            steps.append({
                "step": "monitors",
                "ok": False,
                "error": message,
                "elapsed_sec": 0.0,
            })
            files = _class_files(project, expected)
            return _result(False, "monitors", steps, message, files, started_all)
        steps.append({
            "step": "monitors",
            "ok": True,
            "skipped": "no monitor classes",
            "elapsed_sec": 0.0,
        })
        return _result(True, None, steps, "", [], started_all)

    monitor_failures = []
    for cls_name, cls in monitors.items():
        started = time.time()
        try:
            monitor = _construct_monitor(cls, config, ds, model)
        except _ConstructorMismatch as exc:
            _fail(steps, "monitor:" + cls_name, started, exc)
            files = [f for f in (_module_file(cls),) if f]
            monitor_failures.append({
                "step": "monitor:" + cls_name,
                "error": str(exc),
                "files": files,
            })
            continue
        except Exception as exc:
            # The documented shape bound but the constructor raised: keep its
            # own error text (P-244 H-8).
            _fail(steps, "monitor:" + cls_name, started, exc)
            files = [f for f in (_module_file(cls),) if f]
            monitor_failures.append({
                "step": "monitor:" + cls_name,
                "error": f"{type(exc).__name__}: {exc}",
                "files": files,
            })
            continue
        try:
            _inputs = _monitor_inputs(modules, config, ds, model, cls)
            _call_hook(_fit_hook(monitor), _inputs, model, ds, history)

            def _sample_scores():
                if isinstance(_inputs, dict):
                    steps.append({
                        "step": "monitor_inputs:" + cls_name,
                        "ok": True,
                        "source": "builder",
                        "elapsed_sec": 0.0,
                    })
                return _call_hook(monitor.score, _inputs, model, ds, history)

            stats = _check_scores(cls_name, _sample_scores())
        except AssertionError as first_error:
            # P-250 (W4): v2 re-samples the same monitor within this run
            # before declaring a constant score a contract failure.
            if (
                layers == "v2"
                and "constant (std=0)" in str(first_error)
                and "repeat" not in str(first_error)
            ):
                steps.append({
                    "step": "monitor_repeat:" + cls_name,
                    "ok": True,
                    "note": "re-sampling after constant score",
                    "elapsed_sec": 0.0,
                })
                try:
                    stats = _check_scores(
                        cls_name, _sample_scores(), repeat=True,
                    )
                except Exception as repeat_error:
                    _fail(steps, "monitor:" + cls_name, started, repeat_error)
                    files = [f for f in (_module_file(cls),) if f]
                    monitor_failures.append({
                        "step": "monitor:" + cls_name,
                        "error": (
                            f"{type(repeat_error).__name__}: {repeat_error}"
                        ),
                        "files": files,
                    })
                    continue
            else:
                _fail(steps, "monitor:" + cls_name, started, first_error)
                files = [f for f in (_module_file(cls),) if f]
                monitor_failures.append({
                    "step": "monitor:" + cls_name,
                    "error": f"{type(first_error).__name__}: {first_error}",
                    "files": files,
                })
                continue
        except Exception as exc:
            _fail(steps, "monitor:" + cls_name, started, exc)
            files = [f for f in (_module_file(cls),) if f]
            monitor_failures.append({
                "step": "monitor:" + cls_name,
                "error": f"{type(exc).__name__}: {exc}",
                "files": files,
            })
            continue
        _step(steps, "monitor:" + cls_name, started)
        steps[-1]["stats"] = stats

    # P-300: report every monitor failure at once so one repair round can fix
    # them all instead of discovering them one probe run at a time.
    if monitor_failures:
        failed_files = []
        for failure in monitor_failures:
            for name in failure["files"]:
                if name not in failed_files:
                    failed_files.append(name)
        message = "; ".join(
            f"{item['step']}: {item['error']}"
            for item in monitor_failures[:3]
        )
        return _result(
            False, monitor_failures[0]["step"], steps, message,
            failed_files, started_all, failures=monitor_failures,
        )

    ok, entry_error = _run_entrypoint(project, steps)
    if not ok:
        return _result(
            False, "entrypoint", steps, entry_error, ["main.py"], started_all,
        )

    return _result(True, None, steps, "", [], started_all)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("project_dir", type=Path)
    parser.add_argument("--min-samples", type=int, default=64)
    parser.add_argument("--layers", choices=("v1", "v2"), default="v1")
    parser.add_argument("--expected-monitors", default="")
    args = parser.parse_args()
    expected = [
        name for name in args.expected_monitors.split(",") if name.strip()
    ]
    payload = run(
        args.project_dir.resolve(), args.min_samples, args.layers, expected
    )
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
'''


def _parse_payload(stdout: str) -> dict | None:
    """Return the last JSON object line in *stdout* with an ``ok`` key."""
    for line in reversed((stdout or "").splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict) and "ok" in payload:
            return payload
    return None


# P-291 / D-291-1: the B-station failure (2026-12-04) raised in
# ``models.py:146`` while the probe reported ``files=["training.py"]`` (the
# module that *defines* ``train_model``).  Stage 10 then repaired training.py,
# the real file was never touched, and the repair loop could not progress.
# The innermost generated module in the traceback must be the repair target.
_TRACEBACK_FILE_RE = re.compile(r'File "([^"]+)", line \d+')


def _traceback_module_files(steps: list[dict], exp_dir: Path) -> list[str]:
    """Generated modules named by the last failing step, innermost first."""
    root = Path(exp_dir).resolve()
    for step in reversed(list(steps or [])):
        if step.get("ok", True) or not step.get("traceback"):
            continue
        targets: list[str] = []
        for raw in reversed(_TRACEBACK_FILE_RE.findall(str(step["traceback"]))):
            try:
                rel = Path(raw).resolve().relative_to(root)
            except (OSError, ValueError):
                continue
            if rel.suffix != ".py" or rel.name == "main.py":
                continue
            name = rel.as_posix()
            if name not in targets:
                targets.append(name)
        return targets
    return []


def _run_probe_once(
    exp_dir: Path,
    *,
    timeout_sec: int = 180,
    min_samples: int = 64,
    layers: str = "v1",
    expected_monitors: list[str] | None = None,
) -> ProbeResult:
    """Run the self-contained probe against *exp_dir*.

    The probe script is written to a temporary directory outside the project
    and executed with the current interpreter; the project directory is never
    written to (``sys.dont_write_bytecode`` in the probe keeps ``__pycache__``
    out).  This function never raises.
    """
    exp_dir = Path(exp_dir)
    wall_start = time.monotonic()
    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            script = Path(tmp_dir) / "probe.py"
            script.write_text(PROBE_SCRIPT, encoding="utf-8")
            command = [
                sys.executable,
                str(script),
                str(exp_dir),
                "--min-samples",
                str(min_samples),
                "--layers",
                layers,
            ]
            if expected_monitors:
                command.extend(
                    ["--expected-monitors", ",".join(expected_monitors)]
                )
            completed = subprocess.run(
                command,
                cwd=str(exp_dir),
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
    except subprocess.TimeoutExpired as exc:
        elapsed = round(time.monotonic() - wall_start, 3)
        return ProbeResult(
            ok=False,
            failed_step="timeout",
            error=f"integration probe timeout after {timeout_sec}s: {exc}",
            elapsed_sec=elapsed,
            layer="hard_fail",
            code="timeout",
        )
    except Exception as exc:  # noqa: BLE001 - probe must never raise
        elapsed = round(time.monotonic() - wall_start, 3)
        return ProbeResult(
            ok=False,
            failed_step="probe_error",
            error=(
                "integration probe could not run: "
                f"{type(exc).__name__}: {exc}"
            ),
            elapsed_sec=elapsed,
            layer="hard_fail",
            code="probe_error",
        )

    payload = _parse_payload(completed.stdout)
    if payload is None:
        elapsed = round(time.monotonic() - wall_start, 3)
        tail = (completed.stdout or completed.stderr or "").strip()[-400:]
        return ProbeResult(
            ok=False,
            failed_step="probe_error",
            error=f"unparseable integration probe output: {tail}",
            elapsed_sec=elapsed,
            layer="hard_fail",
            code="probe_error",
        )

    try:
        elapsed = float(
            payload.get("elapsed_sec", round(time.monotonic() - wall_start, 3))
        )
        ok = bool(payload.get("ok"))
        failed_step = payload.get("failed_step")
        error = str(payload.get("error") or "")
        layer = str(payload.get("layer") or "")
        code = str(payload.get("code") or "")
        if layer not in ("hard_fail", "soft_warn", "unknown", "ok"):
            if ok:
                layer, code = "ok", ""
            else:
                layer, code = _classify_failure(failed_step, error, layers)
        steps = list(payload.get("steps") or [])
        files = [str(name) for name in (payload.get("files") or [])]
        # P-291: prepend traceback frames so the repair targets the module that
        # actually raised, not just the module that defines the entry function.
        for name in _traceback_module_files(steps, exp_dir):
            if name not in files:
                files.insert(0, name)
        return ProbeResult(
            ok=ok,
            failed_step=failed_step,
            error=error,
            steps=steps,
            elapsed_sec=elapsed,
            files=files,
            raw=payload,
            layer=layer,
            code=code,
            failures=[
                {
                    "step": str(item.get("step") or ""),
                    "error": str(item.get("error") or ""),
                    "files": [str(name) for name in (item.get("files") or [])],
                }
                for item in (payload.get("failures") or [])
                if isinstance(item, dict)
            ],
        )
    except Exception as exc:  # noqa: BLE001 - probe must never raise
        elapsed = round(time.monotonic() - wall_start, 3)
        return ProbeResult(
            ok=False,
            failed_step="probe_error",
            error=(
                "malformed integration probe payload: "
                f"{type(exc).__name__}: {exc}"
            ),
            elapsed_sec=elapsed,
            raw=payload,
            layer="hard_fail",
            code="probe_error",
        )


_NONFINITE_RE = re.compile(r"\b(?:nan|inf|infinity)\b|non-finite", re.IGNORECASE)


def _is_nonfinite_failure(result: ProbeResult) -> bool:
    """P-244 (H-3): is this a stochastic non-finite failure worth one retry?"""
    if result.ok:
        return False
    if result.failed_step in (
        None, "timeout", "probe_error", "import_modules", "data_entry",
    ):
        return False
    return bool(_NONFINITE_RE.search(result.error or ""))


def run_probe(
    exp_dir: Path,
    *,
    timeout_sec: int = 180,
    min_samples: int = 64,
    layers: str = "v1",
    expected_monitors: list[str] | None = None,
) -> ProbeResult:
    """Run the probe, retrying once on a non-finite failure (P-241 boundary).

    ``layers="v2"`` (P-250) adds in-probe behaviours:
    - a constant monitor score is re-sampled once inside the same run; a
      second constant sample upgrades it to ``hard_fail/monitor_constant_2``,
      while a single constant stays ``soft_warn``;
    - optional-dependency and semantic-input failures get their own layers.
    ``v1`` preserves the historical two-valued result exactly.
    """
    _kwargs: dict = {"timeout_sec": timeout_sec, "min_samples": min_samples}
    if layers != "v1":
        # Keep the historical call signature for v1 so existing fakes/tests
        # that patch ``_run_probe_once`` do not need a ``layers`` parameter.
        _kwargs["layers"] = layers
    if expected_monitors:
        _kwargs["expected_monitors"] = list(expected_monitors)
    result = _run_probe_once(exp_dir, **_kwargs)
    if result.ok or not _is_nonfinite_failure(result):
        return result
    retry = _run_probe_once(exp_dir, **_kwargs)
    retry.raw = dict(retry.raw or {})
    retry.raw["retry_of"] = {
        "failed_step": result.failed_step,
        "error": result.error,
    }
    return retry


def write_probe_report(stage_dir: Path, result: ProbeResult) -> Path:
    """Atomically write ``integration_probe.json`` and return its path."""
    stage_dir = Path(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)
    path = stage_dir / "integration_probe.json"
    payload = {
        "ok": result.ok,
        "layer": result.layer,
        "code": result.code,
        "failed_step": result.failed_step,
        "error": result.error,
        "elapsed_sec": result.elapsed_sec,
        "files": list(result.files),
        "failures": [dict(item) for item in result.failures],
        "steps": list(result.steps),
        "raw": result.raw,
    }
    fd, tmp_name = tempfile.mkstemp(
        dir=str(stage_dir), prefix=".integration_probe.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return path


def dataset_truth(result: ProbeResult | None) -> dict:
    """P-381（E-5）：取 probe 记录的 dataset 真值摘要；缺失返回 ``{}``。

    摘要来自 probe 的 ``dataset_shape`` 步骤（``truth`` 键）：已声明变点与
    ``cal_mask``/``test_mask`` 的闭区间索引范围。旧 probe 结果（无该键）与
    失败 probe 按空映射处理，不改变既有行为。
    """
    steps = getattr(result, "steps", None) or []
    for step in reversed(list(steps)):
        if not isinstance(step, Mapping):
            continue
        truth = step.get("truth")
        if isinstance(truth, Mapping) and truth:
            return dict(truth)
    return {}


# P-290 / D-290-2: a failed probe already leaves ``integration_probe.json``, but
# the B-station run (2026-12-04) could not answer "which file, what signature
# was expected, what did the generated code declare" without reading the
# traceback by hand.  This report keeps those facts machine-readable.
PROBE_REPORT_NAME = "probe_report.json"

_TRACEBACK_TAIL_LINES = 20
_TRAIN_SIGNATURE_RE = re.compile(
    r"train entry signature (.+?); contract requires"
)

_EXPECTED_BY_STEP = {
    "train": (
        "train_model(config, dataset) -> model with forward() "
        "(or (model, history))"
    ),
    "data_entry": (
        "get_dataset(config) -> Mapping with 'X' (2-D, T>=min_samples) "
        "and 'y_next' (length T)"
    ),
    "dataset_none": "get_dataset(config) must return the dataset mapping",
    "dataset_shape": (
        "dataset['X'] must be 2-D with T>=min_samples; len(y_next)==T"
    ),
    "monitors": (
        "all blueprint-declared concrete monitor classes expose score() with "
        "fit_calibration()/fit()"
    ),
    "import_modules": "every generated module must import cleanly",
    "entrypoint": (
        "python main.py must exit 0 without WARN fallback markers"
    ),
    "timeout": "the probe must finish within timeout_sec",
    "probe_error": "the probe must emit a parseable result",
}


def _expected_contract(failed_step: str | None) -> str:
    step = str(failed_step or "")
    if step in _EXPECTED_BY_STEP:
        return _EXPECTED_BY_STEP[step]
    if step.startswith("monitor:"):
        name = step.split(":", 1)[1]
        return (
            f"{name} must accept (config, model, dataset) or a compatible "
            "subset; score() must return a non-empty, finite, non-constant "
            "array"
        )
    return ""


def _actual_signature(error: str) -> str:
    match = _TRAIN_SIGNATURE_RE.search(str(error or ""))
    return match.group(1).strip() if match else ""


def _traceback_tail(result: ProbeResult) -> str:
    for step in reversed(result.steps):
        if not step.get("ok", True) and step.get("traceback"):
            lines = str(step["traceback"]).rstrip().splitlines()
            return "\n".join(lines[-_TRACEBACK_TAIL_LINES:])
    return ""


def build_probe_diagnostics(
    result: ProbeResult, *, target: str = "",
) -> dict:
    """Build the machine-readable failure record (P-290 / D-290-2)."""
    resolved_target = str(target or "") or (
        str(result.files[0]) if result.files else ""
    )
    return {
        "ok": bool(result.ok),
        "layer": result.layer,
        "code": result.code,
        "failed_step": result.failed_step,
        "target": resolved_target,
        "expected": _expected_contract(result.failed_step),
        "actual": _actual_signature(result.error),
        "error": result.error,
        "traceback_tail": _traceback_tail(result),
        "anchors": ["stage-10/integration_probe.json"],
        "steps": [
            {"step": step.get("step"), "ok": step.get("ok", True)}
            for step in result.steps
        ],
        "files": list(result.files),
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def write_probe_diagnostics(
    stage_dir: Path, result: ProbeResult, *, target: str = "",
) -> Path | None:
    """Atomically write ``probe_report.json``; never mask the real failure."""
    stage_dir = Path(stage_dir)
    try:
        stage_dir.mkdir(parents=True, exist_ok=True)
        payload = build_probe_diagnostics(result, target=target)
        path = stage_dir / PROBE_REPORT_NAME
        fd, tmp_name = tempfile.mkstemp(
            dir=str(stage_dir), prefix=".probe_report.", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
            os.replace(tmp_name, path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return path
    except Exception:  # noqa: BLE001 - diagnostics must not mask the failure
        logger.debug("P-290: could not write probe diagnostics", exc_info=True)
        return None
