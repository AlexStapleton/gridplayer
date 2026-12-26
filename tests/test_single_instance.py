"""Handing files to a GridPlayer already running, and starting on its own where
that one can't be reached."""

import ctypes
from pathlib import Path
from types import SimpleNamespace

import pytest

from gridplayer.utils import single_instance


@pytest.fixture
def pipe_name(monkeypatch):
    """The pipe's name for a user's folder and session, as on Windows."""

    def _name(home, session):
        def _session_of(_pid, found):
            found._obj.value = session
            return 1

        windll = SimpleNamespace(
            kernel32=SimpleNamespace(ProcessIdToSessionId=_session_of)
        )
        monkeypatch.setattr(ctypes, "windll", windll, raising=False)
        monkeypatch.setattr(single_instance.Path, "home", lambda: Path(home))

        return single_instance._windows_pipe_name()

    return _name


def test_each_user_and_session_has_a_pipe_of_its_own(pipe_name):
    names = {
        pipe_name("C:/Users/Ann", 1),
        pipe_name("C:/Users/Ann", 2),
        pipe_name("C:/Users/Bób", 1),
    }

    assert len(names) == 3
    assert all(name.startswith("\\\\.\\pipe\\gridplayer-fileopen-") for name in names)
    # Windows' limit, and nothing of the user's name to be read in it
    assert all(len(name) < 256 and name.isascii() for name in names)
    assert not any("Ann" in name for name in names)


def test_a_users_own_is_the_same_each_time(pipe_name):
    assert pipe_name("C:/Users/Ann", 1) == pipe_name("c:/users/ann", 1)


@pytest.fixture
def running(monkeypatch):
    """Another GridPlayer runs, and answers with this."""

    monkeypatch.setattr(single_instance, "is_other_instance_running", lambda: True)
    monkeypatch.setattr(single_instance, "_allow_foreground", lambda: None)

    def _running(answer):
        sent = []

        def _send(data):
            sent.append(data)
            if answer is not None:
                raise answer

        monkeypatch.setattr(single_instance, "_send_data", _send)

        return sent

    return _running


def test_the_files_go_to_the_one_running(running):
    sent = running(None)

    assert single_instance.is_delegated_to_primary(["gridplayer", "a.mp4"])
    assert sent == [["a.mp4"]]


@pytest.mark.parametrize(
    "error",
    [
        # run as administrator
        PermissionError(13, "Access is denied"),
        # busy for as long as is waited
        OSError(121, "The semaphore timeout period has expired"),
        FileNotFoundError(2, "gone"),
        ConnectionRefusedError(),
    ],
)
def test_one_that_cannot_be_reached_is_no_reason_not_to_start(running, error):
    running(error)

    assert not single_instance.is_delegated_to_primary(["gridplayer", "a.mp4"])


class _Client:
    def __init__(self, said):
        self._said = said

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def recv(self):
        if isinstance(self._said, Exception):
            raise self._said
        return self._said


def test_one_that_breaks_off_is_not_the_end_of_listening():
    said = [EOFError(), BrokenPipeError(), ["a.mp4"], None]
    clients = [_Client(each) for each in said]

    listener = single_instance.Listener()
    opened = []
    listener.open_files.connect(opened.append)

    listener._listening_loop(SimpleNamespace(accept=lambda: clients.pop(0)))

    assert opened == [["a.mp4"]]
    assert clients == []


class TestWithNoFolderForSockets:
    """Started by sudo or cron, or in a container: the app ended there."""

    def test_the_users_cache_has_it(self, monkeypatch, tmp_path):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))

        name = Path(single_instance._home_socket_name())

        assert name.is_relative_to(tmp_path)
        assert name.name == "gridplayer-fileopen.socket"

    def test_or_the_home_folder(self, monkeypatch, tmp_path):
        monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
        monkeypatch.setattr(single_instance.Path, "home", lambda: tmp_path)

        assert Path(single_instance._home_socket_name()).is_relative_to(tmp_path)

    def test_one_that_cannot_be_written_in_is_no_reason_not_to_start(self, monkeypatch):
        def _not_ours():
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr(single_instance.env, "IS_LINUX", True)
        monkeypatch.setattr(single_instance, "_is_socket_working", _not_ours)

        assert not single_instance.is_other_instance_running()
