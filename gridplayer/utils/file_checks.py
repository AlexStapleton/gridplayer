"""Whether files are still there, asked off to the side: telling that can
take a while on a network drive that is gone, so it is asked a few at a
time, and told as it is known."""

import contextlib
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal

FILE_CHECKS_AT_ONCE = 4

# What is known by then is told together: a list of 20,000 files told one by one
# was 20,000 times drawn again
TELL_EVERY_S = 0.1


class FileChecks(QObject):
    """What look makes of each file asked about, told by the keys they were
    asked by, many at once."""

    checked = pyqtSignal(dict)

    def __init__(self, look: Callable[[Path], object], parent=None):
        super().__init__(parent)

        self._look = look
        self._waiting: deque[tuple[str, Path]] = deque()
        self._pool = ThreadPoolExecutor(max_workers=FILE_CHECKS_AT_ONCE)

    def check(self, paths: dict[str, Path]):
        self._waiting.extend(paths.items())

        # told from the pool's thread, so always on a later turn of the
        # receiver's: a future done already calls a callback given it at
        # once, in the middle of whoever asked
        for _ in range(min(len(paths), FILE_CHECKS_AT_ONCE)):
            self._pool.submit(self._check_waiting)

    def stop(self):
        self._waiting.clear()
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _check_waiting(self):
        found = {}
        told_at = time.monotonic()

        while True:
            try:
                key, path = self._waiting.popleft()
            except IndexError:
                break

            found[key] = self._look(path)

            if time.monotonic() - told_at >= TELL_EVERY_S:
                self._tell(found)
                found = {}
                told_at = time.monotonic()

        if found:
            self._tell(found)

    def _tell(self, found: dict[str, object]):
        # (the dialog may be gone by the time a slow one is known)
        with contextlib.suppress(RuntimeError):
            self.checked.emit(found)
