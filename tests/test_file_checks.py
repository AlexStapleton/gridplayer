"""Whether files are still there, asked off to the side and each told on
the asker's own thread, on a later turn of it."""

import threading
import time
from pathlib import Path

from PyQt6.QtTest import QTest

from gridplayer.utils.file_checks import FileChecks


def _wait_until(condition, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QTest.qWait(10)
        if condition():
            return True
    return False


def test_a_check_done_at_once_is_not_told_while_asking():
    """A future done already calls a callback given it there and then: the
    List window was marking its files missing while still filling its rows,
    on Linux, where a file is looked for quicker."""

    checks = FileChecks(lambda path: True)
    told = []
    checks.checked.connect(
        lambda found: told.append((found, threading.current_thread()))
    )

    submit = checks._pool.submit

    def submit_and_finish(*args):
        future = submit(*args)
        future.result()
        return future

    checks._pool.submit = submit_and_finish

    try:
        checks.check({"a": Path("a")})

        assert told == []

        assert _wait_until(lambda: told)
        assert told == [({"a": True}, threading.main_thread())]
    finally:
        checks.stop()


def test_many_are_told_together():
    checks = FileChecks(lambda path: path.name)
    told = []
    checks.checked.connect(told.append)

    try:
        checks.check({str(n): Path(str(n)) for n in range(5000)})

        assert _wait_until(lambda: sum(map(len, told)) == 5000)
        assert {k: v for found in told for k, v in found.items()} == {
            str(n): str(n) for n in range(5000)
        }
        assert len(told) < 100
    finally:
        checks.stop()


def test_none_is_nothing_to_tell():
    checks = FileChecks(lambda path: True)
    told = []
    checks.checked.connect(told.append)

    checks.check({})
    checks.stop()
    QTest.qWait(20)

    assert told == []


def test_slow_ones_do_not_keep_the_rest_from_being_told():
    """A drive that is gone: one there takes seconds to be told missing."""

    release = threading.Event()

    def _look(path):
        if path.name == "slow":
            release.wait(5)
        return True

    checks = FileChecks(_look)
    told = {}
    checks.checked.connect(told.update)

    try:
        checks.check({name: Path(name) for name in ("slow", "a", "b", "c")})

        assert _wait_until(lambda: {"a", "b", "c"} <= told.keys())
        assert "slow" not in told
    finally:
        release.set()
        checks.stop()
