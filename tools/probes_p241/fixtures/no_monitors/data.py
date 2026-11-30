import numpy as np


def get_dataset(config=None):
    rng = np.random.default_rng(0)
    T = 128
    X = rng.normal(size=(T, 4))
    y_next = np.roll(X[:, 0], -1)
    y_next[-1] = y_next[-2]
    cal = np.zeros(T, dtype=bool)
    cal[64:96] = True
    test = np.zeros(T, dtype=bool)
    test[96:] = True
    return {
        "X": X,
        "y_next": y_next,
        "vol_proxy": np.abs(X[:, 0]),
        "cal_mask": cal,
        "test_mask": test,
        "changepoint": 112,
        "drift_label": np.zeros(T, dtype=int),
        "custom_key": 42,
    }
