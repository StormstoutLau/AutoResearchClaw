"""Experiment entrypoint.

形态取自 p346 实况：`n_train_steps` 在 HYPERPARAMETERS 里被改成 300，覆盖了
仓库默认的 2000（RESEARCH §2.3 C 类）。
"""

HYPERPARAMETERS = {
    "n_train_steps": 300,
    "hidden_dim": 32,
    "lr": 1e-3,
}


def main() -> None:
    steps = HYPERPARAMETERS["n_train_steps"]
    for step in range(steps):
        _ = step
