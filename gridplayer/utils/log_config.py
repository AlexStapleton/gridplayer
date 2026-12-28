import logging
import sys
import time
from logging.config import dictConfig
from logging.handlers import QueueHandler, QueueListener, RotatingFileHandler
from pathlib import Path

from PyQt6 import QtCore

from gridplayer.utils.qt import is_qt_log_ignored

DISABLED = logging.CRITICAL + 1


class QueueListenerRoot(QueueListener):
    def __init__(self, queue):
        super().__init__(queue, *logging.root.handlers, respect_handler_level=True)

    def handle(self, record):
        if record.levelno < logging.root.level:
            return

        super().handle(record)


class StreamToLogger:
    """
    Fake file-like stream object that redirects writes to a logger instance.
    """

    def __init__(self, logger, log_level=logging.INFO):
        self.logger = logger
        self.log_level = log_level
        self.linebuf = ""

    def write(self, buf):
        for line in buf.rstrip().splitlines():
            self.logger.log(self.log_level, line.rstrip())

    def flush(self):
        """Not used"""

    def isatty(self):
        return False


class QtLogHandler:
    log_level_map = {
        QtCore.QtMsgType.QtDebugMsg: logging.DEBUG,
        QtCore.QtMsgType.QtInfoMsg: logging.INFO,
        QtCore.QtMsgType.QtWarningMsg: logging.WARNING,
        QtCore.QtMsgType.QtCriticalMsg: logging.ERROR,
        QtCore.QtMsgType.QtFatalMsg: logging.CRITICAL,
    }

    def __init__(self):
        self._log = logging.getLogger("QT")

    def handle(self, mode, context, message):
        if is_qt_log_ignored(message):
            return

        log_level = self.log_level_map[mode]

        if context.file is not None:
            log_msg_head = (
                f"qt_message_handler: line: {context.line},"
                f" func: {context.function},"
                f" file: {context.file}"
            )

            self._log.log(log_level, log_msg_head)

        self._log.log(log_level, message.strip())


class RotatingLog(RotatingFileHandler):
    """Goes on in the same file where it can't be put away: Windows won't
    rename one another GridPlayer has open, and every line after was lost."""

    RETRY_S = 600

    _retry_at = 0.0

    def shouldRollover(self, record):
        return time.monotonic() >= self._retry_at and super().shouldRollover(record)

    def doRollover(self):
        if self._can_be_moved():
            super().doRollover()
            return

        self._retry_at = time.monotonic() + self.RETRY_S

    def _can_be_moved(self) -> bool:
        """Tried before anything is: the older logs are moved first, the oldest
        thrown away, and that would be for nothing."""

        if self.stream is not None:
            self.stream.close()
            self.stream = None

        aside = f"{self.baseFilename}.moving"

        try:
            self.rotate(self.baseFilename, aside)
            self.rotate(aside, self.baseFilename)
        except OSError:
            return False
        finally:
            self.stream = self._open()

        return True


def config_log(
    log_path: Path | None,
    log_level: int,
    max_log_size: int | None = None,
    max_log_backups: int | None = None,
):
    config = {
        "version": 1,
        # a module's logger made as it was imported, before this, logs too
        "disable_existing_loggers": False,
        "formatters": {
            # Modify log message format here or replace with your custom formatter class
            "my_formatter": {
                "format": "%(asctime)s (%(process)d) | %(name)s |"
                " %(levelname)s | %(message)s"
            }
        },
        "handlers": {
            "console_stderr": {
                # Sends log messages to stderr
                "class": "logging.StreamHandler",
                "level": "DEBUG",
                "formatter": "my_formatter",
                "stream": sys.__stderr__,
            },
            "file": {
                # Sends all log messages to a file
                "class": "logging.FileHandler",
                "level": "DEBUG",
                "formatter": "my_formatter",
                "filename": str(log_path),
                "encoding": "utf8",
            },
        },
        "root": {
            # In general, this should be kept at 'NOTSET'.
            # Otherwise it would interfere with the log levels set for each handler.
            "level": log_level,
            "handlers": ["console_stderr", "file"],
        },
    }

    if max_log_size is not None and max_log_backups is not None:
        config["handlers"]["file"]["class"] = f"{__name__}.{RotatingLog.__name__}"
        config["handlers"]["file"]["maxBytes"] = max_log_size
        config["handlers"]["file"]["backupCount"] = max_log_backups

    if sys.__stderr__ is None:
        # a packaged one on Windows has no console: each line raised there
        del config["handlers"]["console_stderr"]
        config["root"]["handlers"].remove("console_stderr")

    if log_path is None:
        del config["handlers"]["file"]
        config["root"]["handlers"].remove("file")

    dictConfig(config)


def set_root_level(log_level):
    logging.root.setLevel(log_level)


def child_process_config(queue, log_level):
    h = QueueHandler(queue)

    root = logging.getLogger()
    root.addHandler(h)
    root.setLevel(log_level)
