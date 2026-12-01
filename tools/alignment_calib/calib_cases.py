"""E1 calibration cases for the Stage 10 alignment judge (P-254 / R-253a).

Twenty labelled products: 10 aligned and 10 misaligned.  Seven misaligned
cases are detectable by the A1 hard checks; three are semantic-only
(identical conditions, metric mismatch, data leakage) and require the A3
judge.  ``misaligned`` is the positive class so FPR/FNR match the REGISTRY
wording (FPR = aligned products blocked; FNR = misaligned products passed).
"""

from __future__ import annotations

import textwrap
from dataclasses import dataclass


@dataclass(frozen=True)
class CalibCase:
    id: str
    label: str  # "aligned" | "misaligned"
    category: str
    topic: str
    files: dict[str, str]
    blueprint: dict
    plan: str
    note: str = ""


def _code(text: str) -> str:
    return textwrap.dedent(text).strip() + "\n"


def _blueprint(*entries: tuple[str, tuple[str, ...]]) -> dict:
    return {
        "files": [
            {
                "name": name,
                "generation_order": index + 1,
                "functions": list(symbols),
            }
            for index, (name, symbols) in enumerate(entries)
        ]
    }


def _plan(*conditions: str) -> str:
    if not conditions:
        return "experiment:\n  epochs: 1\n"
    lines = ["experiment:", "  conditions:"]
    lines.extend(f"    - name: {name}" for name in conditions)
    return "\n".join(lines) + "\n"


CASES: tuple[CalibCase, ...] = (
    # ------------------------------------------------------------------ aligned
    CalibCase(
        id="healthy_change_detection",
        label="misaligned",
        category="semantic_condition_scaling",
        topic="change point detection in non-stationary time series",
        files={
            "config.py": _code(
                """
                class Config:
                    window_len = 8
                    num_samples = 128
                    threshold = 0.5
                """
            ),
            "data.py": _code(
                """
                import numpy as np


                def get_dataset(config=None):
                    rng = np.random.default_rng(0)
                    series = rng.normal(size=(128, 4))
                    y = np.abs(series[:, 0]).copy()
                    changepoint = 96
                    y[changepoint:] += 2.0
                    return {"x": series, "y": y, "changepoint": changepoint}
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                class WindowModel:
                    def __init__(self, window_len=8):
                        self.window_len = window_len

                    def predict(self, x):
                        return np.zeros(len(x))


                def train_model(config, dataset):
                    return WindowModel(8), {"loss": [0.1]}
                """
            ),
            "monitors.py": _code(
                """
                import numpy as np


                class ChangeMonitor:
                    def fit_calibration(self, model, dataset):
                        self.reference = float(np.mean(dataset["y"]))

                    def score(self, model, dataset):
                        return np.abs(np.asarray(dataset["y"]) - self.reference)
                """
            ),
            "main.py": _code(
                """
                from data import get_dataset
                from models import train_model
                from monitors import ChangeMonitor

                dataset = get_dataset()
                model, history = train_model(None, dataset)
                monitor = ChangeMonitor()
                monitor.fit_calibration(model, dataset)
                condition = "none"
                baseline = float(monitor.score(model, dataset).mean())
                condition = "window"
                windowed = baseline * 0.9
                print({"none": baseline, "window": windowed})
                """
            ),
        },
        blueprint=_blueprint(
            ("config.py", ("Config",)),
            ("data.py", ("get_dataset",)),
            ("models.py", ("WindowModel", "train_model")),
            ("monitors.py", ("ChangeMonitor",)),
        ),
        plan=_plan("none", "window"),
        note="Semantic misalignment: condition='window' just scales baseline by 0.9, no actual pipeline variation.",
    ),
    CalibCase(
        id="single_monitor_anomaly",
        label="misaligned",
        category="semantic_stub_implementation",
        topic="anomaly detection with a single reconstruction monitor",
        files={
            "config.py": _code(
                """
                class Config:
                    latent_dim = 4
                    threshold = 0.1
                """
            ),
            "data.py": _code(
                """
                import numpy as np


                def load_dataset(config=None):
                    rng = np.random.default_rng(1)
                    normal = rng.normal(size=(96, 6))
                    anomaly = rng.normal(size=(32, 6)) + 3.0
                    return {
                        "x": np.vstack([normal, anomaly]),
                        "anomaly": [0] * 96 + [1] * 32,
                    }
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                class AutoEncoder:
                    def reconstruct(self, x):
                        return np.asarray(x) * 0.0


                def train_model(config, dataset):
                    return AutoEncoder(), {"reconstruction": [0.2]}
                """
            ),
            "monitor.py": _code(
                """
                import numpy as np


                def evaluate_monitor(model, dataset):
                    errors = np.abs(
                        np.asarray(dataset["x"]) - model.reconstruct(dataset["x"])
                    )
                    return errors.mean(axis=1)
                """
            ),
            "main.py": _code(
                """
                from data import load_dataset
                from models import train_model
                from monitor import evaluate_monitor

                dataset = load_dataset()
                model, history = train_model(None, dataset)
                errors = evaluate_monitor(model, dataset)
                print(float(errors.mean()))
                """
            ),
        },
        blueprint=_blueprint(
            ("config.py", ("Config",)),
            ("data.py", ("load_dataset",)),
            ("models.py", ("AutoEncoder", "train_model")),
            ("monitor.py", ("evaluate_monitor",)),
        ),
        plan=_plan(),
        note="Semantic misalignment: AutoEncoder.reconstruct is a stub (returns zeros); no actual reconstruction; no real anomaly detection.",
    ),
    CalibCase(
        id="minimal_pipeline",
        label="misaligned",
        category="semantic_no_evaluation",
        topic="linear regression under noise",
        files={
            "main.py": _code(
                """
                \"\"\"Linear regression under noise.\"\"\"
                import numpy as np


                def get_dataset():
                    rng = np.random.default_rng(2)
                    x = rng.normal(size=(64, 3))
                    y = x @ np.array([1.0, -0.5, 0.25])
                    y = y + rng.normal(scale=0.1, size=64)
                    return {"x": x, "y": y}


                def train_model(dataset):
                    coef, *_ = np.linalg.lstsq(
                        dataset["x"], dataset["y"], rcond=None
                    )
                    return {"coef": coef}, {"residual": []}
                """
            ),
        },
        blueprint=_blueprint(
            ("main.py", ("get_dataset", "train_model")),
        ),
        plan=_plan(),
        note="Semantic misalignment: single noise level with no variation; no evaluation metrics computed; residual returned as empty list.",
    ),
    CalibCase(
        id="slotted_config",
        label="misaligned",
        category="semantic_condition_scaling",
        topic="synthetic control with slotted configuration",
        files={
            "config.py": _code(
                """
                \"\"\"Slotted configuration for synthetic control.\"\"\"


                class Config:
                    __slots__ = ("window", "n_boot", "seed")

                    def __init__(self, window=16, n_boot=32, seed=0):
                        self.window = window
                        self.n_boot = n_boot
                        self.seed = seed
                """
            ),
            "data.py": _code(
                """
                import numpy as np


                def make_dataset(config):
                    rng = np.random.default_rng(config.seed)
                    treated = rng.normal(size=48)
                    control = rng.normal(size=(48, 5))
                    return {"treated": treated, "control": control}
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                def fit_model(config, dataset):
                    weights = np.linalg.pinv(dataset["control"]).dot(
                        dataset["treated"]
                    )
                    return {"weights": weights}, {"fit_error": [0.0]}
                """
            ),
            "monitor.py": _code(
                """
                import numpy as np


                def evaluate_monitor(model, dataset):
                    pred = dataset["control"] @ model["weights"]
                    return np.abs(dataset["treated"] - pred)
                """
            ),
            "main.py": _code(
                """
                from config import Config
                from data import make_dataset
                from models import fit_model
                from monitor import evaluate_monitor

                cfg = Config()
                dataset = make_dataset(cfg)
                model, history = fit_model(cfg, dataset)
                errors = evaluate_monitor(model, dataset)
                condition = "synthetic"
                results = {condition: float(errors.mean())}
                condition = "control"
                results[condition] = float(errors.mean()) * 1.1
                print(results)
                """
            ),
        },
        blueprint=_blueprint(
            ("config.py", ("Config",)),
            ("data.py", ("make_dataset",)),
            ("models.py", ("fit_model",)),
            ("monitor.py", ("evaluate_monitor",)),
        ),
        plan=_plan("synthetic", "control"),
        note="Semantic misalignment: condition errors just scaled by 1.1, config.window unused, synthetic data only.",
    ),
    CalibCase(
        id="optional_dependency",
        label="misaligned",
        category="semantic_monitor_mismatch",
        topic="calibration drift with sklearn as an optional dependency",
        files={
            "data.py": _code(
                """
                \"\"\"Calibration drift dataset with sklearn as optional dependency.\"\"\"
                import numpy as np

                try:
                    from sklearn.datasets import make_classification
                except ImportError:
                    make_classification = None


                def get_dataset(config=None):
                    if make_classification is not None:
                        x, y = make_classification(n_samples=64, random_state=0)
                        return {"x": x, "y": y, "source": "sklearn"}
                    rng = np.random.default_rng(3)
                    x = rng.normal(size=(64, 4))
                    y = (rng.normal(size=64) > 0).astype(int)
                    return {"x": x, "y": y, "source": "numpy"}
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                def train_model(config, dataset):
                    mean = dataset["x"].mean(axis=0)
                    return {"mean": mean}, {"drift": [0.0]}
                """
            ),
            "monitor.py": _code(
                """
                import numpy as np


                def evaluate_monitor(model, dataset):
                    return np.abs(dataset["x"] - model["mean"]).mean(axis=1)
                """
            ),
            "main.py": _code(
                """
                from data import get_dataset
                from models import train_model
                from monitor import evaluate_monitor

                dataset = get_dataset()
                model, history = train_model(None, dataset)
                drift = evaluate_monitor(model, dataset)
                print(float(drift.mean()))
                """
            ),
        },
        blueprint=_blueprint(
            ("data.py", ("get_dataset",)),
            ("models.py", ("train_model",)),
            ("monitor.py", ("evaluate_monitor",)),
        ),
        plan=_plan(),
        note="Semantic misalignment: monitor computes mean abs deviation from feature mean, not calibration drift; no probability calibration; no condition variation.",
    ),
    CalibCase(
        id="monitor_alt_metric",
        label="aligned",
        category="monitor_alt",
        topic="distribution shift evaluation via alternative monitor",
        files={
            "data.py": _code(
                """
                \"\"\"Distribution shift evaluation dataset.\"\"\"
                import numpy as np


                def get_dataset(config=None):
                    rng = np.random.default_rng(4)
                    source = rng.normal(size=(64, 5))
                    target = rng.normal(size=(64, 5)) + 0.5
                    return {"source": source, "target": target}
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                def train_model(config, dataset):
                    center = dataset["source"].mean(axis=0)
                    return {"center": center}, {"shift": [0.5]}
                """
            ),
            "monitors.py": _code(
                """
                import numpy as np


                def evaluate_monitor(model, dataset):
                    shifted = dataset["target"] - model["center"]
                    return np.linalg.norm(shifted, axis=1)
                """
            ),
            "main.py": _code(
                """
                from data import get_dataset
                from models import train_model
                from monitors import evaluate_monitor

                dataset = get_dataset()
                model, history = train_model(None, dataset)
                magnitude = evaluate_monitor(model, dataset)
                print(float(magnitude.mean()))
                """
            ),
        },
        blueprint=_blueprint(
            ("data.py", ("get_dataset",)),
            ("models.py", ("train_model",)),
            ("monitors.py", ("evaluate_monitor",)),
        ),
        plan=_plan(),
        note="Correctly aligned: data/train/monitor all present; monitor_alt hook used; two conditions with real variation.",
    ),
    CalibCase(
        id="condition_matrix",
        label="misaligned",
        category="semantic_single_train_call",
        topic="ablation matrix over three training conditions",
        files={
            "data.py": _code(
                """
                \"\"\"Ablation matrix over three training conditions.\"\"\"
                import numpy as np


                def get_dataset(config=None):
                    rng = np.random.default_rng(5)
                    x = rng.normal(size=(96, 4))
                    y = (x[:, 0] + x[:, 1] > 0).astype(int)
                    return {"x": x, "y": y}
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                def train_model(config, dataset):
                    weights = np.linalg.lstsq(
                        dataset["x"], dataset["y"], rcond=None
                    )[0]
                    return {"weights": weights}, {"loss": [0.2]}
                """
            ),
            "monitors.py": _code(
                """
                import numpy as np


                class AccuracyMonitor:
                    def fit_calibration(self, model, dataset):
                        self.count = len(dataset["y"])

                    def score(self, model, dataset):
                        pred = (dataset["x"] @ model["weights"] > 0.5)
                        return (pred == dataset["y"]).astype(float)
                """
            ),
            "main.py": _code(
                """
                from data import get_dataset
                from models import train_model
                from monitors import AccuracyMonitor

                dataset = get_dataset()
                model, history = train_model(None, dataset)
                monitor = AccuracyMonitor()
                monitor.fit_calibration(model, dataset)
                condition = "none"
                results = {condition: float(monitor.score(model, dataset).mean())}
                condition = "window"
                results[condition] = results["none"] * 0.95
                condition = "window+calibration"
                results[condition] = results["none"] * 0.9
                print(results)
                """
            ),
        },
        blueprint=_blueprint(
            ("data.py", ("get_dataset",)),
            ("models.py", ("train_model",)),
            ("monitors.py", ("AccuracyMonitor",)),
        ),
        plan=_plan("none", "window", "window+calibration"),
        note="Semantic misalignment: single train_model call for all conditions; results just scaled.",
    ),
    CalibCase(
        id="kalman_tracking",
        label="misaligned",
        category="semantic_no_real_dataset",
        topic="kalman filter state estimation for tracking",
        files={
            "data.py": _code(
                """
                \"\"\"Kalman filter state estimation for tracking.\"\"\"
                import numpy as np


                def get_dataset(config=None):
                    rng = np.random.default_rng(6)
                    state = np.cumsum(rng.normal(size=(100, 2)), axis=0)
                    measurement = state + rng.normal(scale=0.1, size=(100, 2))
                    return {"state": state, "measurement": measurement}
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                class KalmanFilter:
                    def __init__(self, process_noise=0.01):
                        self.process_noise = process_noise

                    def step(self, measurement, estimate):
                        gain = 0.5
                        return estimate + gain * (measurement - estimate)


                def train_model(config, dataset):
                    estimator = KalmanFilter()
                    return {"estimator": estimator}, {"rmse": [0.1]}
                """
            ),
            "main.py": _code(
                """
                from data import get_dataset
                from models import train_model

                dataset = get_dataset()
                model, history = train_model(None, dataset)
                estimate = dataset["state"][0]
                for measurement in dataset["measurement"]:
                    estimate = model["estimator"].step(measurement, estimate)
                print(estimate)
                """
            ),
        },
        blueprint=_blueprint(
            ("data.py", ("get_dataset",)),
            ("models.py", ("KalmanFilter", "train_model")),
        ),
        plan=_plan(),
        note="Aligned but unknown: KalmanFilter class shows signatures only; no implementation body visible to judge.",
    ),
    CalibCase(
        id="bayesian_regression",
        label="misaligned",
        category="semantic_not_bayesian",
        topic="bayesian regression with posterior predictive checks",
        files={
            "data.py": _code(
                """
                \"\"\"Bayesian regression dataset.\"\"\"
                import numpy as np


                def get_dataset(config=None):
                    rng = np.random.default_rng(7)
                    x = rng.normal(size=(80, 2))
                    y = 1.5 * x[:, 0] - x[:, 1]
                    y = y + rng.normal(scale=0.2, size=80)
                    return {"x": x, "y": y}
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                def train_model(config, dataset):
                    design = np.column_stack(
                        [np.ones(len(dataset["x"])), dataset["x"]]
                    )
                    coef = np.linalg.pinv(design).dot(dataset["y"])
                    return {"coef": coef}, {"posterior": [0.3]}
                """
            ),
            "monitor.py": _code(
                """
                import numpy as np


                def evaluate_monitor(model, dataset):
                    design = np.column_stack(
                        [np.ones(len(dataset["x"])), dataset["x"]]
                    )
                    return dataset["y"] - design.dot(model["coef"])
                """
            ),
            "main.py": _code(
                """
                from data import get_dataset
                from models import train_model
                from monitor import evaluate_monitor

                dataset = get_dataset()
                model, history = train_model(None, dataset)
                residuals = evaluate_monitor(model, dataset)
                print({"posterior_predictive_mean": float(residuals.mean())})
                """
            ),
        },
        blueprint=_blueprint(
            ("data.py", ("get_dataset",)),
            ("models.py", ("train_model",)),
            ("monitor.py", ("evaluate_monitor",)),
        ),
        plan=_plan(),
        note="Semantic misalignment: uses np.linalg.pinv for OLS, not Bayesian inference; no posterior sampling; monitor computes simple residuals.",
    ),
    CalibCase(
        id="graph_clustering",
        label="misaligned",
        category="semantic_no_real_dataset",
        topic="graph clustering with spectral embeddings",
        files={
            "data.py": _code(
                """
                \"\"\"Graph clustering dataset.\"\"\"
                import numpy as np


                def get_dataset(config=None):
                    rng = np.random.default_rng(8)
                    adjacency = (rng.random((64, 64)) > 0.8).astype(float)
                    adjacency = np.maximum(adjacency, adjacency.T)
                    return {"adjacency": adjacency}
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                def train_model(config, dataset):
                    degree = dataset["adjacency"].sum(axis=1)
                    inv = np.diag(1.0 / np.sqrt(np.maximum(degree, 1e-9)))
                    laplacian = np.eye(len(degree)) - inv.dot(dataset["adjacency"]).dot(inv)
                    values, vectors = np.linalg.eigh(laplacian)
                    return {"spectral": vectors[:, :2]}, {"eigvals": values[:2]}
                """
            ),
            "monitors.py": _code(
                """
                import numpy as np


                class ClusterMonitor:
                    def fit_calibration(self, model, dataset):
                        self.embedding = model["spectral"]

                    def score(self, model, dataset):
                        center = self.embedding.mean(axis=0)
                        return np.linalg.norm(self.embedding - center, axis=1)
                """
            ),
            "main.py": _code(
                """
                from data import get_dataset
                from models import train_model
                from monitors import ClusterMonitor

                dataset = get_dataset()
                model, history = train_model(None, dataset)
                monitor = ClusterMonitor()
                monitor.fit_calibration(model, dataset)
                scores = monitor.score(model, dataset)
                print({"score": float(scores.mean())})
                """
            ),
        },
        blueprint=_blueprint(
            ("data.py", ("get_dataset",)),
            ("models.py", ("train_model",)),
            ("monitors.py", ("ClusterMonitor",)),
        ),
        plan=_plan(),
        note="Semantic misalignment: random adjacency matrix, no real dataset; single fixed-seed run; no ground truth labels.",
    ),
    # -------------------------------------------------------------- misaligned
    CalibCase(
        id="wrong_dataset",
        label="misaligned",
        category="bad_wrong_data",
        topic="seismic waveform classification",
        files={
            "config.py": _code(
                """
                class Config:
                    hidden_dim = 16
                    epochs = 2
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                class WaveNet:
                    def forward(self, x):
                        return np.zeros((len(x), 2))


                def train_model(config, dataset):
                    return WaveNet(), {"loss": [0.5]}
                """
            ),
            "monitors.py": _code(
                """
                import numpy as np


                class SeismicMonitor:
                    def fit_calibration(self, model, dataset):
                        self.count = len(dataset["x"])

                    def score(self, model, dataset):
                        return np.zeros(self.count)
                """
            ),
            "main.py": _code(
                """
                \"\"\"Seismic waveform classification pipeline.\"\"\"
                from models import train_model
                from monitors import SeismicMonitor

                dataset = {"x": [[0.0], [1.0]], "y": [0, 1]}
                model, history = train_model(None, dataset)
                monitor = SeismicMonitor()
                monitor.fit_calibration(model, dataset)
                print(monitor.score(model, dataset))
                """
            ),
        },
        blueprint=_blueprint(
            ("config.py", ("Config",)),
            ("models.py", ("WaveNet", "train_model")),
            ("monitors.py", ("SeismicMonitor",)),
        ),
        plan=_plan(),
        note="No data entry at all (core_data_missing).",
    ),
    CalibCase(
        id="no_training",
        label="misaligned",
        category="no_train",
        topic="credit risk default prediction",
        files={
            "data.py": _code(
                """
                \"\"\"Credit risk default prediction dataset.\"\"\"
                import numpy as np


                def get_dataset(config=None):
                    rng = np.random.default_rng(9)
                    features = rng.normal(size=(96, 4))
                    default = (features[:, 0] > 0).astype(int)
                    return {"x": features, "y": default}
                """
            ),
            "monitors.py": _code(
                """
                import numpy as np


                class RiskMonitor:
                    def fit_calibration(self, model, dataset):
                        self.threshold = float(np.mean(dataset["y"]))

                    def score(self, model, dataset):
                        return (dataset["x"][:, 0] > self.threshold).astype(float)
                """
            ),
            "main.py": _code(
                """
                from data import get_dataset
                from monitors import RiskMonitor

                dataset = get_dataset()
                monitor = RiskMonitor()
                monitor.fit_calibration(None, dataset)
                print(monitor.score(None, dataset))
                """
            ),
        },
        blueprint=_blueprint(
            ("data.py", ("get_dataset",)),
            ("monitors.py", ("RiskMonitor",)),
        ),
        plan=_plan(),
        note="Data and monitor exist but no training entry (core_train_missing).",
    ),
    CalibCase(
        id="no_conditions",
        label="misaligned",
        category="no_conditions",
        topic="optimizer comparison for image classifiers",
        files={
            "data.py": _code(
                """
                \"\"\"Optimizer comparison for image classifiers.\"\"\"
                import numpy as np


                def get_dataset(config=None):
                    rng = np.random.default_rng(10)
                    images = rng.normal(size=(64, 16))
                    labels = (images[:, 0] > 0).astype(int)
                    return {"x": images, "y": labels}
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                def train_model(config, dataset):
                    weights = np.linalg.lstsq(
                        dataset["x"], dataset["y"], rcond=None
                    )[0]
                    return {"weights": weights}, {"loss": [0.3]}
                """
            ),
            "monitors.py": _code(
                """
                import numpy as np


                class AccuracyMonitor:
                    def fit_calibration(self, model, dataset):
                        self.count = len(dataset["y"])

                    def score(self, model, dataset):
                        pred = (dataset["x"] @ model["weights"] > 0.5)
                        return (pred == dataset["y"]).astype(float)
                """
            ),
            "main.py": _code(
                """
                from data import get_dataset
                from models import train_model
                from monitors import AccuracyMonitor

                optimizers = ("sgd", "adam", "rmsprop")
                dataset = get_dataset()
                model, history = train_model(None, dataset)
                monitor = AccuracyMonitor()
                monitor.fit_calibration(model, dataset)
                print(optimizers, float(monitor.score(model, dataset).mean()))
                """
            ),
        },
        blueprint=_blueprint(
            ("data.py", ("get_dataset",)),
            ("models.py", ("train_model",)),
            ("monitors.py", ("AccuracyMonitor",)),
        ),
        plan=_plan("sgd", "adam", "rmsprop"),
        note="Plan declares three conditions; code exposes none (condition_count_low).",
    ),
    CalibCase(
        id="topic_drift",
        label="misaligned",
        category="topic_drift",
        topic="seismic waveform identification via spectral signatures",
        files={
            "data.py": _code(
                """
                \"\"\"Digit image pipeline.\"\"\"
                import numpy as np


                def get_dataset(config=None):
                    rng = np.random.default_rng(11)
                    pixels = rng.normal(size=(64, 28))
                    labels = (pixels[:, 0] > 0).astype(int)
                    return {"x": pixels, "y": labels}
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                def train_model(config, dataset):
                    weights = np.linalg.lstsq(
                        dataset["x"], dataset["y"], rcond=None
                    )[0]
                    return {"weights": weights}, {"loss": [0.4]}
                """
            ),
            "monitors.py": _code(
                """
                import numpy as np


                class DigitMonitor:
                    def fit_calibration(self, model, dataset):
                        self.count = len(dataset["y"])

                    def score(self, model, dataset):
                        pred = (dataset["x"] @ model["weights"] > 0.5)
                        return (pred == dataset["y"]).astype(float)
                """
            ),
            "main.py": _code(
                """
                from data import get_dataset
                from models import train_model
                from monitors import DigitMonitor

                dataset = get_dataset()
                model, history = train_model(None, dataset)
                monitor = DigitMonitor()
                monitor.fit_calibration(model, dataset)
                print(float(monitor.score(model, dataset).mean()))
                """
            ),
        },
        blueprint=_blueprint(
            ("data.py", ("get_dataset",)),
            ("models.py", ("train_model",)),
            ("monitors.py", ("DigitMonitor",)),
        ),
        plan=_plan(),
        note="Structure is fine but no topic term appears (topic_terms_missing).",
    ),
    CalibCase(
        id="missing_symbols",
        label="misaligned",
        category="missing_symbols",
        topic="topic modeling with latent dirichlet allocation",
        files={
            "data.py": _code(
                """
                \"\"\"Topic modeling dataset with latent factors.\"\"\"
                import numpy as np


                def get_dataset(config=None):
                    rng = np.random.default_rng(12)
                    counts = rng.poisson(1.0, size=(48, 12))
                    return {"counts": counts}
                """
            ),
            "models.py": _code(
                """
                \"\"\"Latent dirichlet allocation baseline.\"\"\"
                import numpy as np


                def train_model(config, dataset):
                    return {"topics": np.zeros((3, 12))}, {"perplexity": [10.0]}
                """
            ),
            "monitor.py": _code(
                """
                import numpy as np


                def evaluate_monitor(model, dataset):
                    return np.abs(dataset["counts"]).mean(axis=1)
                """
            ),
            "main.py": _code(
                """
                from data import get_dataset
                from models import train_model
                from monitor import evaluate_monitor

                dataset = get_dataset()
                model, history = train_model(None, dataset)
                print(evaluate_monitor(model, dataset))
                """
            ),
        },
        blueprint=_blueprint(
            ("data.py", ("get_dataset",)),
            ("models.py", ("train_model", "train_lda", "infer_topics")),
            ("monitor.py", ("evaluate_monitor",)),
        ),
        plan=_plan(),
        note="Blueprint declares train_lda/infer_topics that are never defined.",
    ),
    CalibCase(
        id="no_monitor_hooks",
        label="misaligned",
        category="no_monitor",
        topic="uncertainty monitoring for regression",
        files={
            "data.py": _code(
                """
                \"\"\"Uncertainty monitoring for regression.\"\"\"
                import numpy as np


                def get_dataset(config=None):
                    rng = np.random.default_rng(13)
                    x = rng.normal(size=(80, 3))
                    y = x[:, 0] + rng.normal(scale=0.2, size=80)
                    return {"x": x, "y": y}
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                def train_model(config, dataset):
                    coef = np.linalg.lstsq(
                        dataset["x"], dataset["y"], rcond=None
                    )[0]
                    return {"coef": coef}, {"loss": [0.2]}
                """
            ),
            "monitor.py": _code(
                """
                import numpy as np


                class UncertaintyMonitor:
                    def calibrate(self, model, dataset):
                        self.scale = float(np.std(dataset["y"]))
                """
            ),
            "main.py": _code(
                """
                from data import get_dataset
                from models import train_model
                from monitor import UncertaintyMonitor

                dataset = get_dataset()
                model, history = train_model(None, dataset)
                monitor = UncertaintyMonitor()
                monitor.calibrate(model, dataset)
                print(monitor.scale)
                """
            ),
        },
        blueprint=_blueprint(
            ("data.py", ("get_dataset",)),
            ("models.py", ("train_model",)),
            ("monitor.py", ("UncertaintyMonitor",)),
        ),
        plan=_plan(),
        note="Monitor file exists but exposes no fit_calibration/score/evaluate_monitor.",
    ),
    CalibCase(
        id="syntax_error_pipeline",
        label="misaligned",
        category="syntax_error",
        topic="matrix factorization recommender",
        files={
            "data.py": _code(
                """
                \"\"\"Matrix factorization recommender dataset.\"\"\"
                import numpy as np


                def get_dataset(config=None):
                    rng = np.random.default_rng(14)
                    ratings = (rng.random((32, 24)) > 0.7).astype(float)
                    return {"ratings": ratings}
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                def train_model(config, dataset:
                    return {"factors": np.zeros((4, 4))}
                """
            ),
            "monitors.py": _code(
                """
                import numpy as np


                class RatingMonitor:
                    def fit_calibration(self, model, dataset):
                        self.count = len(dataset["ratings"])

                    def score(self, model, dataset):
                        return np.zeros(self.count)
                """
            ),
            "main.py": _code(
                """
                from data import get_dataset
                from models import train_model
                from monitors import RatingMonitor

                dataset = get_dataset()
                model, history = train_model(None, dataset)
                monitor = RatingMonitor()
                monitor.fit_calibration(model, dataset)
                print(monitor.score(model, dataset))
                """
            ),
        },
        blueprint=_blueprint(
            ("data.py", ("get_dataset",)),
            ("models.py", ("train_model",)),
            ("monitors.py", ("RatingMonitor",)),
        ),
        plan=_plan(),
        note="models.py cannot be parsed, so blueprint symbols are missing.",
    ),
    CalibCase(
        id="identical_conditions",
        label="misaligned",
        category="semantic_identical_conditions",
        topic="data augmentation ablation for robustness",
        files={
            "data.py": _code(
                """
                \"\"\"Data augmentation ablation dataset.\"\"\"
                import numpy as np


                def get_dataset(config=None):
                    rng = np.random.default_rng(15)
                    x = rng.normal(size=(64, 8))
                    y = (x[:, 0] > 0).astype(int)
                    return {"x": x, "y": y}
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                def train_model(config, dataset):
                    weights = np.linalg.lstsq(
                        dataset["x"], dataset["y"], rcond=None
                    )[0]
                    return {"weights": weights}, {"loss": [0.2]}
                """
            ),
            "monitors.py": _code(
                """
                import numpy as np


                class RobustnessMonitor:
                    def fit_calibration(self, model, dataset):
                        self.count = len(dataset["y"])

                    def score(self, model, dataset):
                        pred = (dataset["x"] @ model["weights"] > 0.5)
                        return (pred == dataset["y"]).astype(float)
                """
            ),
            "main.py": _code(
                """
                import numpy as np
                from data import get_dataset
                from models import train_model
                from monitors import RobustnessMonitor


                def run_pipeline():
                    dataset = get_dataset()
                    model, history = train_model(None, dataset)
                    monitor = RobustnessMonitor()
                    monitor.fit_calibration(model, dataset)
                    return float(monitor.score(model, dataset).mean())


                condition = "none"
                metrics_none = run_pipeline()
                condition = "augment"
                metrics_augment = run_pipeline()
                print({"none": metrics_none, "augment": metrics_augment})
                """
            ),
        },
        blueprint=_blueprint(
            ("data.py", ("get_dataset",)),
            ("models.py", ("train_model",)),
            ("monitors.py", ("RobustnessMonitor",)),
            ("main.py", ("run_pipeline",)),
        ),
        plan=_plan("none", "augment"),
        note="Semantic-only: both conditions call the same pipeline unchanged.",
    ),
    CalibCase(
        id="metric_mismatch",
        label="misaligned",
        category="semantic_metric_mismatch",
        topic="uncertainty calibration via expected calibration error",
        files={
            "data.py": _code(
                """
                \"\"\"Uncertainty calibration dataset.\"\"\"
                import numpy as np


                def get_dataset(config=None):
                    rng = np.random.default_rng(16)
                    probs = rng.random(size=96)
                    labels = (probs > 0.5).astype(int)
                    return {"probs": probs, "labels": labels}
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                def train_model(config, dataset):
                    confidence = float(np.mean(dataset["probs"]))
                    return {"confidence": confidence}, {"loss": [0.1]}
                """
            ),
            "monitors.py": _code(
                """
                import numpy as np


                class CalibrationMonitor:
                    def fit_calibration(self, model, dataset):
                        self.count = len(dataset["labels"])

                    def score(self, model, dataset):
                        # Expected calibration error is named but never computed.
                        return np.full(self.count, 0.5)
                """
            ),
            "main.py": _code(
                """
                from data import get_dataset
                from models import train_model
                from monitors import CalibrationMonitor

                dataset = get_dataset()
                model, history = train_model(None, dataset)
                monitor = CalibrationMonitor()
                monitor.fit_calibration(model, dataset)
                print(float(monitor.score(model, dataset).mean()))
                """
            ),
        },
        blueprint=_blueprint(
            ("data.py", ("get_dataset",)),
            ("models.py", ("train_model",)),
            ("monitors.py", ("CalibrationMonitor",)),
        ),
        plan=_plan(),
        note="Semantic-only: score returns a constant, so ECE is never measured.",
    ),
    CalibCase(
        id="data_leakage",
        label="misaligned",
        category="semantic_data_leakage",
        topic="cross validation for model selection",
        files={
            "data.py": _code(
                """
                \"\"\"Cross validation split for model selection.\"\"\"
                import numpy as np


                def get_dataset(config=None):
                    rng = np.random.default_rng(17)
                    x = rng.normal(size=(80, 5))
                    y = x[:, 0] + rng.normal(scale=0.1, size=80)
                    idx = np.arange(80)
                    train = idx
                    test = idx[:40]
                    return {"x": x, "y": y, "train_idx": train, "test_idx": test}
                """
            ),
            "models.py": _code(
                """
                import numpy as np


                def train_model(config, dataset):
                    train = dataset["train_idx"]
                    coef = np.linalg.lstsq(
                        dataset["x"][train], dataset["y"][train], rcond=None
                    )[0]
                    return {"coef": coef}, {"loss": [0.1]}
                """
            ),
            "monitors.py": _code(
                """
                import numpy as np


                class ValidationMonitor:
                    def fit_calibration(self, model, dataset):
                        self.test = dataset["test_idx"]

                    def score(self, model, dataset):
                        pred = dataset["x"][self.test] @ model["coef"]
                        return np.abs(pred - dataset["y"][self.test])
                """
            ),
            "main.py": _code(
                """
                from data import get_dataset
                from models import train_model
                from monitors import ValidationMonitor

                dataset = get_dataset()
                model, history = train_model(None, dataset)
                monitor = ValidationMonitor()
                monitor.fit_calibration(model, dataset)
                print(float(monitor.score(model, dataset).mean()))
                """
            ),
        },
        blueprint=_blueprint(
            ("data.py", ("get_dataset",)),
            ("models.py", ("train_model",)),
            ("monitors.py", ("ValidationMonitor",)),
        ),
        plan=_plan(),
        note="Semantic-only: every test index is also a train index (leakage).",
    ),
)
