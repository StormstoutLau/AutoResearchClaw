"""P-345: probe binds monitor hooks by parameter name; adjoint grad needs a graph.

B station ``g7-baseline-p344`` failed Stage 10 on two classes:

* ``OutputVolatilityMonitor.fit_calibration(self, dataset, model)`` was called
  as ``(model, dataset)`` because the probe dispatched on arity only.
* ``models.py`` returned ``torch.stack(hs)`` from ``_run`` and then asked
  ``torch.autograd.grad(loss, h)`` for its gradient.  The stack is a copy that
  the loss never consumed, so it is not on the graph path.
"""

from __future__ import annotations

import ast
import inspect

from researchclaw.experiment.validator import (
    check_adjoint_grad_stacked_input,
    deep_validate_files,
)
from researchclaw.pipeline.integration_probe import (
    PROBE_SCRIPT,
    ProbeResult,
    repair_issues,
)

ADJOINT_MODELS = (
    "import torch\n"
    "\n"
    "class Net(torch.nn.Module):\n"
    "    def _run(self, x):\n"
    "        h = x * 2\n"
    "        tau = x + 1\n"
    "        pred = self.out(h).squeeze(-1)\n"
    "        return torch.stack([pred], dim=1), torch.stack([h], dim=1), tau\n"
    "\n"
    "    def adjoint_lambda(self, x, y):\n"
    "        pred, h, tau = self._run(x)\n"
    "        loss = ((pred - y) ** 2).mean()\n"
    "        lambda_t = torch.autograd.grad(loss, h, create_graph=True)[0]\n"
    "        return lambda_t, h, tau\n"
)


def _load_probe_helpers() -> dict:
    """Compile the embedded probe helpers so tests exercise the real script."""
    tree = ast.parse(PROBE_SCRIPT)
    wanted = {"_call_method", "_positional_count"}
    body = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in wanted
    ]
    body.extend(
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "_DATASET_PARAM_NAMES"
            for target in node.targets
        )
    )
    module = ast.Module(body=body, type_ignores=[])
    namespace: dict = {"inspect": inspect}
    exec(compile(module, "probe_helpers", "exec"), namespace)  # noqa: S102
    return namespace


CALL_METHOD = _load_probe_helpers()["_call_method"]


class DatasetFirst:
    def __init__(self) -> None:
        self.seen = None

    def fit_calibration(self, dataset, model):
        self.seen = (dataset, model)


class ModelFirst:
    def __init__(self) -> None:
        self.seen = None

    def fit_calibration(self, model, dataset):
        self.seen = (model, dataset)


class DatasetOnly:
    def __init__(self) -> None:
        self.seen = None

    def fit_calibration(self, dataset):
        self.seen = dataset


class DatasetModelHistory:
    def __init__(self) -> None:
        self.seen = None

    def fit_calibration(self, dataset, model, history):
        self.seen = (dataset, model, history)


def test_dataset_first_hook_receives_dataset_not_model():
    monitor = DatasetFirst()

    CALL_METHOD(monitor.fit_calibration, "MODEL", {"X": 1}, None)

    assert monitor.seen == ({"X": 1}, "MODEL")


def test_model_first_hook_keeps_historical_order():
    monitor = ModelFirst()

    CALL_METHOD(monitor.fit_calibration, "MODEL", {"X": 1}, None)

    assert monitor.seen == ("MODEL", {"X": 1})


def test_dataset_only_hook_receives_dataset():
    monitor = DatasetOnly()

    CALL_METHOD(monitor.fit_calibration, "MODEL", {"X": 1}, None)

    assert monitor.seen == {"X": 1}


def test_dataset_first_hook_with_history_keeps_history_third():
    monitor = DatasetModelHistory()
    history = [1, 2]

    CALL_METHOD(monitor.fit_calibration, "MODEL", {"X": 1}, history)

    assert monitor.seen == ({"X": 1}, "MODEL", history)


def test_check_adjoint_grad_flags_stacked_hidden_state():
    warnings = check_adjoint_grad_stacked_input(ADJOINT_MODELS, "models.py")

    assert len(warnings) == 1
    assert "adjoint_grad_stacked_input" in warnings[0]
    assert "'h'" in warnings[0]


def test_adjoint_grad_not_risky_when_helper_returns_connected_state():
    code = (
        "import torch\n"
        "class Net(torch.nn.Module):\n"
        "    def _run(self, x):\n"
        "        h = x * 2\n"
        "        return h, torch.stack([h], dim=1)\n"
        "    def adjoint_lambda(self, x):\n"
        "        h, stacked = self._run(x)\n"
        "        return torch.autograd.grad(h.sum(), h)[0]\n"
    )

    assert check_adjoint_grad_stacked_input(code, "models.py") == []


def test_adjoint_grad_not_risky_when_grad_uses_other_position():
    code = (
        "import torch\n"
        "class Net(torch.nn.Module):\n"
        "    def _run(self, x):\n"
        "        h = x * 2\n"
        "        return torch.stack([h], dim=1), h\n"
        "    def adjoint_lambda(self, x):\n"
        "        stacked, h = self._run(x)\n"
        "        return torch.autograd.grad(h.sum(), h)[0]\n"
    )

    assert check_adjoint_grad_stacked_input(code, "models.py") == []


def test_deep_validate_files_reports_stacked_input():
    warnings = deep_validate_files({"models.py": ADJOINT_MODELS})

    assert any("adjoint_grad_stacked_input" in w for w in warnings)


def test_repair_issues_adds_gradient_graph_hint():
    result = ProbeResult(
        ok=False,
        failed_step="monitor:HierarchicalTauKLFrechetMonitor",
        error=(
            "RuntimeError: The differentiated Tensor at index 0 appears to not "
            "have been used in the graph. Set allow_unused=True if this is the "
            "desired behavior."
        ),
    )

    text = repair_issues(result, "models.py")

    assert "Gradient-graph defect" in text
    assert "allow_unused=True" in text
    assert "stacked hidden state" in text
