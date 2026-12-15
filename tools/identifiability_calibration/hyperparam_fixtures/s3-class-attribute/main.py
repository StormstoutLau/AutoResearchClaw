"""实验入口：声明与设计一致，但日志里出现了看着像配置的字符串。"""

import logging

logger = logging.getLogger(__name__)

CONFIG = {"n_train_steps": 2000}


def main() -> None:
    logger.info("hidden_dim=24 (compiled)")
