#!/usr/bin/env python3
"""P-241 R-1 replay probe (DESIGN v1.1, A-1..A-5).

Standalone: runs inside a generated experiment directory with the project's
own interpreter, imports its modules, and reports the first failing contract
step.  This is a replay tool for the A-1/A-2 acceptance checks, not the
production integration_probe yet.

Usage:
    python run_probe.py --project DIR [--out probe.json] [--min-samples 64]
"""

from __future__ import annotations

import argparse
import ast
import importlib
import json
import sys
import time
import traceback
from pathlib import Path

DATA_PREFIXES = ("get_", "load_", "make_", "build_")
DATA_SUFFIX = "dataset"
TRAIN_NAMES = ("train_model", "fit_model", "train")

# A-6: probing must not write into the project directory (no __pycache__).
sys.dont_write_bytecode = True


def _result(ok, failed_step, steps, error=None):
    return {
        "ok": ok,
        "failed_step": failed_step,
        "steps": steps,
        "error": error,
        "elapsed_sec": round(
            sum(float(s.get("elapsed_sec", 0.0)) for s in steps), 3
        ),
    }


def _step(steps, name, started):
    steps.append({"step": name, "ok": True, "elapsed_sec": time.time() - started})
    return steps[-1]


def _fail(steps, name, started, exc):
    steps.append({
        "step": name,
        "ok": False,
        "error": f"{type(exc).__name__}: {exc}",
        "traceback": traceback.format_exc(limit=6),
        "elapsed_sec": time.time() - started,
    })
    return None


def _load_modules(project: Path):
    sys.path.insert(0, str(project))
    modules = {}
    for path in sorted(project.glob("*.py")):
        if path.name == "main.py":
            continue
        try:
            modules[path.stem] = importlib.import_module(path.stem)
        except Exception as exc:  # noqa: BLE001 - import failure is a finding
            modules[path.stem] = exc
    return modules


def _find_config(modules):
    for module in modules.values():
        if isinstance(module, Exception):
            continue
        cls = getattr(module, "Config", None)
        if isinstance(cls, type):
            try:
                return cls()
            except Exception:  # noqa: BLE001 - try the next candidate
                continue
    return None


class _ProbeConfig:
    """Copy of the project config with a reduced workload (D-7)."""

    def __init__(self, base):
        if base is not None:
            for key, value in vars(base).items():
                setattr(self, key, value)
        for key, value in (
            ("model_epochs", 2), ("num_samples", 256), ("seq_len", 16),
            ("window_len", 8), ("kl_mc_samples", 128),
            ("adjoint_mc_samples", 2), ("batch_size", 32),
        ):
            setattr(self, key, value)


def _call_dataset(modules, config):
    for name, module in modules.items():
        if isinstance(module, Exception):
            continue
        for attr, fn in vars(module).items():
            if not callable(fn) or not attr.endswith(DATA_SUFFIX):
                continue
            if not attr.startswith(DATA_PREFIXES):
                continue
            try:
                return attr, fn(config)
            except TypeError:
                try:
                    return attr, fn()
                except Exception:  # noqa: BLE001 - keep looking
                    continue
            except Exception:  # noqa: BLE001 - keep looking
                continue
    return None, None


def _train(modules, config, dataset):
    for name in TRAIN_NAMES:
        for module in modules.values():
            if isinstance(module, Exception):
                continue
            fn = getattr(module, name, None)
            if not callable(fn):
                continue
            try:
                return name, fn(config, dataset)
            except TypeError:
                try:
                    return name, fn(dataset)
                except Exception:  # noqa: BLE001 - surfaced by caller
                    raise
    return None, None


def _abstract_class(node: ast.ClassDef) -> bool:
    for item in node.body:
        if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if item.name not in ("fit_calibration", "score", "detect"):
            continue
        body = [n for n in item.body if not isinstance(n, ast.Expr)
                or not isinstance(n.value, ast.Constant)]
        if not body:
            return True
        if all(isinstance(n, (ast.Raise, ast.Pass)) for n in body):
            return True
    return False


def _monitor_classes(project: Path, modules):
    found = {}
    for path in sorted(project.glob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            methods = {n.name for n in node.body
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
            if not {"fit_calibration", "score"} <= methods:
                continue
            if _abstract_class(node):
                continue
            module = modules.get(path.stem)
            if module is None or isinstance(module, Exception):
                continue
            cls = getattr(module, node.name, None)
            if isinstance(cls, type):
                found[node.name] = cls
    parents = set()
    for cls in found.values():
        parents.update(b.__name__ for b in cls.__mro__[1:])
    return {name: cls for name, cls in found.items() if name not in parents}


def _check_dataset(dataset):
    import numpy as np

    if dataset is None:
        raise AssertionError("dataset is None")
    if isinstance(dataset, dict):
        return dataset
    if isinstance(dataset, (tuple, list)) and len(dataset) >= 2:
        return {"X": dataset[0], "y_next": dataset[1]}
    raise AssertionError(f"unsupported dataset type {type(dataset).__name__}")


def _check_shapes(ds, min_samples):
    import numpy as np

    if "X" not in ds:
        raise AssertionError("dataset has no 'X' key")
    X = np.asarray(ds["X"])
    if X.ndim != 2:
        raise AssertionError(f"X must be 2-D, got {X.shape}")
    if X.shape[0] < min_samples:
        raise AssertionError(f"X has T={X.shape[0]} < min_samples={min_samples}")
    if not np.isfinite(X).all():
        raise AssertionError("X contains non-finite values")
    if "y_next" in ds and len(np.asarray(ds["y_next"])) != X.shape[0]:
        raise AssertionError("len(y_next) != T")
    for key in ("cal_mask", "test_mask"):
        if key in ds:
            mask = np.asarray(ds[key], dtype=bool)
            if len(mask) != X.shape[0] or not mask.any():
                raise AssertionError(f"{key} is empty or mis-sized")


def _check_scores(name, scores):
    import numpy as np

    arr = np.asarray(scores, dtype=float).ravel()
    if arr.size == 0:
        raise AssertionError(f"{name}.score() returned an empty array")
    if not np.isfinite(arr).all():
        raise AssertionError(f"{name}.score() returned non-finite values")
    std = float(np.std(arr))
    if std == 0.0:
        raise AssertionError(f"{name}.score() is constant (std=0)")
    return {
        "n": int(arr.size),
        "min": float(arr.min()),
        "max": float(arr.max()),
        "std": std,
    }


def _safe_call(fn, *args):
    try:
        return fn(*args)
    except TypeError:
        return fn(*args[1:])


def run(project: Path, min_samples: int):
    steps = []
    started = time.time()
    modules = _load_modules(project)
    _step(steps, "import_modules", started)

    config = _ProbeConfig(_find_config(modules))

    started = time.time()
    name, dataset = _call_dataset(modules, config)
    if name is None:
        return _result(False, "data_entry", steps, "no white-listed data entry found")
    try:
        if dataset is None:
            raise AssertionError("dataset is None")
    except AssertionError as exc:
        _fail(steps, "dataset_none", started, exc)
        return _result(False, "dataset_none", steps, "dataset is None")
    _step(steps, f"data:{name}", started)

    started = time.time()
    try:
        ds = _check_dataset(dataset)
        _check_shapes(ds, min_samples)
    except Exception as exc:  # noqa: BLE001 - assertion is the verdict
        _fail(steps, "dataset_shape", started, exc)
        return _result(False, "dataset_shape", steps, f"{type(exc).__name__}: {exc}")
    _step(steps, "dataset_shape", started)

    started = time.time()
    try:
        train_name, trained = _train(modules, config, ds)
        if train_name is None:
            raise AssertionError("no white-listed training entry found")
        model = trained[0] if isinstance(trained, (tuple, list)) else trained
        history = (
            trained[1]
            if isinstance(trained, (tuple, list)) and len(trained) > 1
            else None
        )
        if not callable(getattr(model, "forward", None)):
            raise AssertionError("trained model has no forward()")
    except Exception as exc:  # noqa: BLE001 - assertion is the verdict
        _fail(steps, "train", started, exc)
        return _result(False, "train", steps, f"{type(exc).__name__}: {exc}")
    _step(steps, f"train:{train_name}", started)

    monitors = _monitor_classes(project, modules)
    if not monitors:
        steps.append({"step": "monitors", "ok": True, "skipped": "no monitor classes"})
        return _result(True, None, steps)

    for cls_name, cls in monitors.items():
        started = time.time()
        try:
            monitor = cls(config)
        except (TypeError, AttributeError) as exc:
            _fail(
                steps, f"monitor:{cls_name}", started,
                AssertionError(
                    f"{cls_name} must accept (config), not (window): {exc}"
                ),
            )
            return _result(
                False, f"monitor:{cls_name}", steps,
                f"{cls_name} must accept (config), not (window): {exc}",
            )
        try:
            if history is None:
                _safe_call(monitor.fit_calibration, model, ds)
                scores = _safe_call(monitor.score, model, ds)
            else:
                _safe_call(monitor.fit_calibration, model, ds, history)
                scores = _safe_call(monitor.score, model, ds, history)
            stats = _check_scores(cls_name, scores)
        except Exception as exc:  # noqa: BLE001 - assertion is the verdict
            _fail(steps, f"monitor:{cls_name}", started, exc)
            return _result(
                False, f"monitor:{cls_name}", steps,
                f"{type(exc).__name__}: {exc}",
            )
        _step(steps, f"monitor:{cls_name}", started)
        steps[-1]["stats"] = stats

    return _result(True, None, steps)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--min-samples", type=int, default=64)
    args = parser.parse_args()

    payload = run(args.project.resolve(), args.min_samples)
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
