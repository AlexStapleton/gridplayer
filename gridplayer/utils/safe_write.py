"""A file of the user's written over without the old one lost on the way."""

import contextlib
import errno
import os
import shutil
from pathlib import Path

# no file of our own can be put beside it, or put in its place: a folder that
# isn't ours to write to, a file mounted on its own, a name already as long as
# it can be, or on Windows a file another program has open
_ONLY_IN_PLACE = frozenset(
    {errno.EACCES, errno.EPERM, errno.EROFS, errno.EBUSY, errno.ENAMETOOLONG}
)


def write_safely(path: Path, data: bytes) -> None:
    """Written beside it first, then put in its place: a full disk or a crash
    leaves the old file as it was.

    Where only the file itself can be written to, it is written over. A file
    that is read-only is refused, as it would be written to directly.
    """

    # the file a link leads to is the one replaced, not the link
    path = Path(os.path.realpath(path))

    if path.exists():
        with path.open("r+b"):
            pass

    part = path.with_name(f"{path.name}.{os.getpid()}.part")

    try:
        _replace(path, part, data)
    except OSError as e:
        with contextlib.suppress(OSError):
            part.unlink()

        if e.errno not in _ONLY_IN_PLACE:
            raise

        path.write_bytes(data)


def _replace(path: Path, part: Path, data: bytes) -> None:
    part.write_bytes(data)

    # who may read it stays as it was
    with contextlib.suppress(OSError):
        shutil.copymode(path, part)

    part.replace(path)
