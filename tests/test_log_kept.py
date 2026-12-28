"""The log goes on where its file can't be put away, and the app starts where it
can't be opened."""

import logging

import pytest

from gridplayer.main import init_log as init_log_module
from gridplayer.utils import log_config
from gridplayer.utils.log_config import RotatingLog, config_log


@pytest.fixture(autouse=True)
def _root_as_it_was():
    root = logging.root
    handlers, level = list(root.handlers), root.level

    yield

    for handler in root.handlers:
        if handler not in handlers:
            handler.close()
    root.handlers[:] = handlers
    root.setLevel(level)


def _record(text):
    return logging.LogRecord("test", logging.INFO, "", 0, text, None, None)


def test_another_app_with_the_log_open_loses_no_line(tmp_path, monkeypatch):
    """Windows won't have it renamed then."""

    log = RotatingLog(tmp_path / "a.log", maxBytes=50, backupCount=1, encoding="utf8")
    tries = []

    def _in_use(*_args):
        tries.append(1)
        raise PermissionError(13, "The process cannot access the file")

    monkeypatch.setattr(log, "rotate", _in_use)

    for n in range(20):
        log.emit(_record(f"line number {n}"))
    log.close()

    text = (tmp_path / "a.log").read_text(encoding="utf8")
    assert text.splitlines() == [f"line number {n}" for n in range(20)]
    # nor is it tried at each of them
    assert len(tries) == 1


def test_older_logs_are_not_lost_to_a_try_that_fails(tmp_path, monkeypatch):
    """Python throws the oldest away first, then finds the log in use."""

    (tmp_path / "a.log.1").write_text("the one before", encoding="utf8")
    log = RotatingLog(tmp_path / "a.log", maxBytes=50, backupCount=1, encoding="utf8")

    def _in_use(*_args):
        raise PermissionError(13, "The process cannot access the file")

    monkeypatch.setattr(log, "rotate", _in_use)
    for n in range(10):
        log.emit(_record(f"line number {n}"))
    log.close()

    assert (tmp_path / "a.log.1").read_text(encoding="utf8") == "the one before"


def test_put_away_as_ever_where_it_can_be(tmp_path):
    config_log(tmp_path / "a.log", logging.INFO, max_log_size=50, max_log_backups=1)

    for n in range(5):
        logging.getLogger("test").info(f"line number {n}")

    assert (tmp_path / "a.log.1").is_file()


def test_with_no_console_nothing_is_said_to_one(tmp_path, monkeypatch):
    monkeypatch.setattr(log_config.sys, "__stderr__", None)

    config_log(tmp_path / "a.log", logging.INFO)

    assert [type(h) for h in logging.root.handlers] == [logging.FileHandler]


def test_a_log_that_cannot_be_opened_is_no_reason_not_to_start(tmp_path, monkeypatch):
    # a file where its folder should be
    (tmp_path / "file").touch()
    monkeypatch.setattr(
        init_log_module, "get_app_data_dir", lambda: tmp_path / "file" / "data"
    )
    monkeypatch.setattr(init_log_module, "qInstallMessageHandler", lambda _h: None)

    init_log_module.init_log()

    assert not any(isinstance(h, logging.FileHandler) for h in logging.root.handlers)
