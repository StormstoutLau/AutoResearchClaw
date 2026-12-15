"""Model definition.

p346 的「两套超参真值并存」：main.py 声明 hidden_dim=32，这里实际建的是 24。
"""

HIDDEN_DIM = 24


def build(in_dim: int) -> tuple[int, int]:
    return (in_dim, HIDDEN_DIM)
