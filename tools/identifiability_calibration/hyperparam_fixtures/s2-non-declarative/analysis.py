"""分析辅助函数：这里的名字出现在非声明性位置，一律不该当成配置。

覆盖三类非声明用法：函数内由数据推出的值、函数默认参数、循环变量。
"""


def probe_hidden_dim(x) -> int:
    hidden_dim = x.shape[1]
    return hidden_dim


def replay(n_train_steps: int = 300) -> range:
    return range(n_train_steps)


for n_train_steps in range(300):
    _ = n_train_steps

SHAPES = {"hidden_dim": None}
