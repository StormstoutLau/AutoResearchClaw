"""训练器：超参以类属性形式声明，不在 main.py 里。"""


class Trainer:
    HIDDEN_DIM = 24

    def __init__(self) -> None:
        self.hidden_dim = self.HIDDEN_DIM
