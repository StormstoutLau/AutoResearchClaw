import numpy as np


class BaseMonitor:
    def __init__(self, config):
        self.config = config

    def fit_calibration(self, model, dataset, history=None):
        raise NotImplementedError

    def score(self, model, dataset, history=None):
        raise NotImplementedError


class MarkerMonitor(BaseMonitor):
    """Leaf monitor; asserts the probe passes the original dataset mapping."""

    def fit_calibration(self, model, dataset, history=None):
        assert "custom_key" in dataset, "dataset was rebuilt by the probe"
        assert dataset["custom_key"] == 42, "dataset marker changed"
        assert "vol_proxy" in dataset, "vol_proxy missing"
        self.ref = float(np.mean(dataset["vol_proxy"]))

    def score(self, model, dataset, history=None):
        return np.linspace(0.0, 1.0, 16)
