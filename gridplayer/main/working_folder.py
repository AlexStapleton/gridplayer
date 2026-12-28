"""The folder the app is started in, let go of."""

import os
import sys
from pathlib import Path

from gridplayer.params import env
from gridplayer.utils.app_dir import ENV_USER_DATA_DIR
from gridplayer.utils.misc import is_url

# given in the environment as paths, that can be relative to the folder
_PATHS_GIVEN = (
    ENV_USER_DATA_DIR,
    "GP_LIBMPV_PATH",
    "GP_CHROMIUM_PATH",
    "PYTHON_VLC_LIB_PATH",
    "PYTHON_VLC_MODULE_PATH",
)


def leave_working_folder() -> None:
    """What was given relative to it, made whole: the files to open too, which
    can go to a GridPlayer already running, started in another folder.

    And on Windows, gone from it. Explorer starts the app in the video's folder,
    which can't be renamed then, nor its USB stick ejected, for as long as the app
    runs, whatever it plays by then.
    """

    sys.argv[1:] = [_whole(arg) for arg in sys.argv[1:]]

    for name in _PATHS_GIVEN:
        given = os.environ.get(name, "").strip()

        if given:
            os.environ[name] = str(Path(given).expanduser().absolute())

    if env.IS_WINDOWS:
        try:
            os.chdir(Path.home())
        except OSError:
            # no home to go to: left where it is
            return


def _whole(arg: str) -> str:
    return arg if is_url(arg) else str(Path(arg).absolute())
