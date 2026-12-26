"""Whether files are still there, asked off to the side: telling that can
take a while on a network drive that is gone, so it is asked a few at a
time, and told as it is known."""

import threading
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

FILE_CHECKS_AT_ONCE = 4

# What is known by then is told together: a list of 20,000 files told one by one
# was 20,000 times drawn again
TELL_EVERY_MS = 100


class FileChecks(QObject):
    """What look makes of each file asked about, told by the keys they were
    asked by, many at once."""

    checked = pyqtSignal(dict)

    def __init__(self, look: Callable[[Path], object], parent=None):
        super().__init__(parent)

        self._look = look
        self._waiting: deque[tuple[str, Path]] = deque()

        # what each of them found so far, not told yet: gathered here, for one
        # still looking on a drive that is gone not to hold back the rest
        self._found: dict[str, object] = {}
        self._left = 0
        self._found_lock = threading.Lock()

        self._tell_timer = QTimer(self)
        self._tell_timer.setInterval(TELL_EVERY_MS)
        self._tell_timer.timeout.connect(self._tell)

        self._pool = ThreadPoolExecutor(max_workers=FILE_CHECKS_AT_ONCE)

    def check(self, paths: dict[str, Path]):
        if not paths:
            return

        with self._found_lock:
            self._left += len(paths)

        self._waiting.extend(paths.items())

        # told on a later turn of the receiver's, never in the middle of
        # whoever asked
        self._tell_timer.start()

        for _ in range(min(len(paths), FILE_CHECKS_AT_ONCE)):
            self._pool.submit(self._check_waiting)

    def stop(self):
        self._waiting.clear()
        self._tell_timer.stop()
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _check_waiting(self):
        while True:
            try:
                key, path = self._waiting.popleft()
            except IndexError:
                return

            found = self._look(path)

            with self._found_lock:
                self._found[key] = found

    def _tell(self):
        with self._found_lock:
            found, self._found = self._found, {}
            self._left -= len(found)

            if not self._left:
                self._tell_timer.stop()

        if found:
            self.checked.emit(found)
