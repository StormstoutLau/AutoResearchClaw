"""P-323: probe monitor construction must respect tuning-only signatures.

p321 generated ``HierarchicalTauFrechetMonitor(window=None, w=None, ...)``.
The probe's positional fallback passed the probe config into ``window`` and
died with ``int() argument ... not '_ProbeConfig'``.

``_construct_monitor`` lives inside the generated probe script template
(``PROBE_SCRIPT``), so the tests execute the template in an isolated
namespace instead of importing a module-level function.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from researchclaw.pipeline.integration_probe import PROBE_SCRIPT

CONFIG = SimpleNamespace(seed=0)
MODEL = object()
DATASET = {"X": [1.0]}


def _probe_namespace() -> dict:
    namespace: dict = {"__name__": "probe_template_test"}
    exec(compile(PROBE_SCRIPT, "<probe>", "exec"), namespace)  # noqa: S102
    return namespace


@pytest.fixture(scope="module")
def probe() -> dict:
    return _probe_namespace()


class TuningOnly:
    def __init__(self, window=None, w=None, tau=0.1, levels=3, **kwargs):
        self.window = int(
            window if window is not None else (w if w is not None else 16)
        )
        self.tau = tau
        self.levels = levels


class WithConfig:
    def __init__(self, config):
        self.config = config


class ModelFirst:
    def __init__(self, model, config):
        self.model = model
        self.config = config


class InternalTypeError:
    def __init__(self, first, second=None):
        self.value = int(first)


def test_tuning_only_constructor_uses_no_args(probe: dict) -> None:
    monitor = probe["_construct_monitor"](TuningOnly, CONFIG, DATASET, MODEL)

    assert monitor.window == 16
    assert monitor.tau == 0.1


def test_config_parameter_still_receives_config(probe: dict) -> None:
    monitor = probe["_construct_monitor"](WithConfig, CONFIG, DATASET, MODEL)

    assert monitor.config is CONFIG


def test_name_mapping_prefers_named_params(probe: dict) -> None:
    monitor = probe["_construct_monitor"](ModelFirst, CONFIG, DATASET, MODEL)

    assert monitor.model is MODEL
    assert monitor.config is CONFIG


def test_internal_type_error_is_reported_as_constructor_mismatch(
    probe: dict,
) -> None:
    with pytest.raises(probe["_ConstructorMismatch"]) as excinfo:
        probe["_construct_monitor"](InternalTypeError, CONFIG, DATASET, MODEL)

    assert "no arguments" in str(excinfo.value)
