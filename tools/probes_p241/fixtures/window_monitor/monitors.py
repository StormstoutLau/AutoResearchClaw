import numpy as np


class WindowMonitor:
    """A monitor whose constructor expects an integer window (the C-3 bug)."""

    def __init__(self, window):
        self.window = int(window)

    def fit_calibration(self, model, dataset, history=None):
        self.ref = np.asarray(dataset["X"])[: self.window]

    def score(self, model, dataset, history=None):
        return np.arange(16, dtype=float)
