import logging
import logging.config

import yaml

from helpon.core.config import CONFIG_DIR, get_settings


def setup_logging() -> None:
    path = CONFIG_DIR / "logging.yaml"
    if path.exists():
        logging.config.dictConfig(yaml.safe_load(path.read_text()))
    logging.getLogger().setLevel(get_settings().log_level)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
