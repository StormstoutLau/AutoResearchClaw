import numpy as np


class TinyModel:
    def forward(self, x):
        x = np.asarray(x)
        return {
            "hidden": x,
            "pred": np.zeros((x.shape[0], x.shape[1] - 1, 1)),
            "tau": np.ones(x.shape[-1]),
        }


def train_model(config, dataset):
    return TinyModel(), {"grad_norm": [1.0]}
