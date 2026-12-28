import logging

from PyQt6.QtCore import qInstallMessageHandler

from gridplayer.settings import Settings
from gridplayer.utils import log_config
from gridplayer.utils.app_dir import get_app_data_dir
from gridplayer.version import __app_name__


def init_log():
    log_path = get_app_data_dir() / f"{__app_name__.lower()}.log"

    if Settings().get("logging/log_limit"):
        max_log_size = max(Settings().get("logging/log_limit_size"), 1) * 1024 * 1024
        max_log_backups = max(Settings().get("logging/log_limit_backups"), 1)
    else:
        max_log_size = None
        max_log_backups = None

    log_level = Settings().get("logging/log_level")

    try:
        log_config.config_log(
            log_path=log_path,
            log_level=log_level,
            max_log_size=max_log_size,
            max_log_backups=max_log_backups,
        )
    except (OSError, ValueError) as e:
        # a portable copy in a folder that can't be written in, say: dictConfig
        # says it with a ValueError. No reason not to start
        log_config.config_log(log_path=None, log_level=log_level)
        logging.getLogger(__name__).warning(f"No log is kept: {e} ({e.__cause__})")

    log_qt = log_config.QtLogHandler()
    qInstallMessageHandler(log_qt.handle)
