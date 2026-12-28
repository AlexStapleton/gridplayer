"""Streamlink plugins of the user's own: Python files in a folder beside
settings.ini, asked about each link while "Use my Streamlink plugins" is on.

A plugin is a program, run with all the user may do. So it's off until turned on
in Settings, and nothing opened, such as a playlist, can turn it on or name one.

Streamlink can load a folder too, but stops at the first file with an error in
it, and runs every file again for each session.
"""

import hashlib
import logging
import sys
import threading
from dataclasses import dataclass, field
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from typing import TYPE_CHECKING

from gridplayer.settings import Settings
from gridplayer.utils.app_dir import get_app_data_dir

# slow to import, and Settings needs only the folder
if TYPE_CHECKING:
    from streamlink import Streamlink
    from streamlink.plugin import Plugin

FOLDER_NAME = "streamlink_plugins"

SETTING = "streaming/streamlink_plugins"

# left out: the example, and any put aside
_NOT_A_PLUGIN = "_"

EXAMPLE_NAME = "_example.py"
EXAMPLE = """\
# A Streamlink plugin for GridPlayer. Copy this file, name it after the site
# ("mysite.py", without the "_" in front) and change it.
#
# How to write one: https://streamlink.github.io/api/plugin.html
# Look at the site's requests in your browser's developer tools (F12, Network)
# to see where it gets its stream from.

import re

from streamlink.plugin import Plugin, pluginmatcher
from streamlink.stream.hls import HLSStream


@pluginmatcher(re.compile(r"https?://(?:www\\.)?mysite\\.example/watch/(?P<id>\\w+)"))
class MySite(Plugin):
    def _get_streams(self):
        # asked with GridPlayer's cookies, proxy and user agent
        info = self.session.http.get(
            f"https://mysite.example/api/{self.match['id']}.json"
        ).json()

        self.title = info["title"]

        # an .m3u8 of several sizes. If its host wants to be told where the
        # viewer comes from, add: headers={"Referer": self.url}
        return HLSStream.parse_variant_playlist(self.session, info["hls"])


__plugin__ = MySite
"""

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class FailedPlugin:
    file_name: str
    # what went wrong, or None for a file with no plugin in it
    error: str | None


@dataclass(frozen=True)
class UserPlugins:
    plugins: dict[str, type["Plugin"]] = field(default_factory=dict)
    failed: tuple[FailedPlugin, ...] = ()


# links are resolved on threads of their own, many at once
_lock = threading.Lock()
_loaded: tuple[tuple, UserPlugins] | None = None

# see session_with_plugins
_table_lock = threading.Lock()
_table: tuple[UserPlugins | None, object] | None = None


def plugins_dir() -> Path:
    return get_app_data_dir() / FOLDER_NAME


def make_plugins_dir() -> Path:
    """The folder, with an example in it where it is new."""

    folder = plugins_dir()

    if not folder.is_dir():
        folder.mkdir(parents=True)
        (folder / EXAMPLE_NAME).write_text(EXAMPLE, encoding="utf-8")

    return folder


def session_with_plugins() -> "Streamlink":
    """A session to look a link up with: Streamlink's plugins, and the user's
    where that is on. One named as one of Streamlink's own is used in its
    place.

    They all share one table of them. Read anew for each session it took half of
    what looking a link up does.
    """

    global _table

    from streamlink import Streamlink

    users = user_plugins() if Settings().get(SETTING) else None

    with _table_lock:
        if _table is None or _table[0] is not users:
            _table = users, _shared_table(users)

        table = _table[1]

    session = Streamlink(plugins_builtin=False)
    session.plugins = table

    # Streamlink 8 caches resolve_url on the class, keeping a whole session
    # (headers and cookies included) for each successful redirect. Bind the
    # original method to this one-shot session so recursive lookups use it too.
    lookup = Streamlink.resolve_url
    if hasattr(lookup, "cache_info") and hasattr(lookup, "__wrapped__"):
        session.resolve_url = lookup.__wrapped__.__get__(session)

    return session


def _shared_table(users: "UserPlugins | None"):
    from streamlink.session.plugins import StreamlinkPlugins

    class _SharedPlugins(StreamlinkPlugins):
        """Looked through by many threads: one of Streamlink's own is loaded,
        and put in, as the first link of its site is."""

        def __init__(self):
            super().__init__()

            self._lock = threading.Lock()

        def match_url(self, url):
            with self._lock:
                return super().match_url(url)

    table = _SharedPlugins()

    if users is not None:
        table.update(users.plugins)

    return table


def is_user_plugin(plugin_class: type["Plugin"]) -> bool:
    with _lock:
        return _loaded is not None and plugin_class in _loaded[1].plugins.values()


def failure_txt(name: str, error: BaseException) -> str:
    """What went wrong in one of the user's plugins, and where in it."""

    return f"{name}.py: {_error_txt(error)}"


def user_plugins() -> UserPlugins:
    """The plugins in the folder, each loaded once for as long as no file
    there changes."""

    global _loaded

    with _lock:
        files = _plugin_files()
        stamp = tuple(files.items())

        if _loaded is None or _loaded[0] != stamp:
            _loaded = stamp, _load(list(files))

        return _loaded[1]


def argument_defaults(plugin_class: type["Plugin"]) -> dict | None:
    """The options one of the user's plugins says it has, at their defaults, as
    Streamlink's command line gives them. None for a plugin of Streamlink's."""

    if not is_user_plugin(plugin_class) or not plugin_class.arguments:
        return None

    return {
        argument.dest: argument.default
        for argument in plugin_class.arguments
        if argument.default is not None
    }


def _plugin_files() -> dict[Path, bytes]:
    """The files there, each with what tells its text from another: when it was
    written and its size don't, for two edits a moment apart on Windows, whose
    files are dated by a clock that ticks 64 times a second."""

    found = {}

    try:
        paths = sorted(plugins_dir().glob("*.py"))
    except OSError:
        return found

    for path in paths:
        if path.name.startswith(_NOT_A_PLUGIN):
            continue

        try:
            found[path] = hashlib.sha256(path.read_bytes()).digest()
        except OSError:
            continue

    return found


def _load(paths: list[Path]) -> UserPlugins:
    plugins, failed = {}, []

    for path in paths:
        try:
            plugin = _load_file(path)
        # a plugin can as well end the process as it is read
        except (Exception, SystemExit) as e:
            _log.warning(f"Streamlink plugin {path.name} failed to load", exc_info=True)
            failed.append(FailedPlugin(path.name, _error_txt(e)))
            continue

        if plugin is None:
            _log.warning(f"No Streamlink plugin in {path.name}")
            failed.append(FailedPlugin(path.name, None))
            continue

        plugins[path.stem] = plugin

        # Streamlink keeps its plugins to warnings: theirs say what they say, as
        # far as the app's own log level lets them
        logging.getLogger(plugin.__module__).setLevel(logging.root.level or 1)

    if plugins:
        _log.info(f"Streamlink plugins of the user's: {', '.join(plugins)}")

    return UserPlugins(plugins, tuple(failed))


class _SourceLoader(SourceFileLoader):
    """Read from the source each time, with no .pyc left in the folder: one is
    told apart by the second it was written in, too coarse for a file just
    edited."""

    def path_stats(self, path):
        raise OSError(f"Not cached: {path}")


def _load_file(path: Path) -> "type[Plugin] | None":
    from streamlink.plugin import Plugin

    # the name Streamlink gives one loaded from a folder
    name = f"streamlink.plugins.{path.stem}"

    loader = _SourceLoader(name, str(path))
    module = module_from_spec(spec_from_loader(name, loader))

    before = sys.modules.get(name)
    sys.modules[name] = module

    try:
        loader.exec_module(module)
    except BaseException:
        if before is None:
            del sys.modules[name]
        else:
            sys.modules[name] = before
        raise

    plugin = getattr(module, "__plugin__", None)

    if isinstance(plugin, type) and issubclass(plugin, Plugin):
        return plugin

    return None


def _error_txt(error: BaseException) -> str:
    said = f"{type(error).__name__}: {error}"

    if isinstance(error, SyntaxError):
        # its own text ends with the file and the line
        return said

    line = _line_of(error)

    return said if line is None else f"{said} (line {line})"


def _line_of(error: BaseException) -> int | None:
    """The last line of the plugin itself on the way to the error."""

    line = None
    trace = error.__traceback__

    while trace is not None:
        if trace.tb_frame.f_globals.get("__name__", "").startswith(
            "streamlink.plugins."
        ):
            line = trace.tb_lineno
        trace = trace.tb_next

    return line
