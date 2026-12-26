"""Streamlink plugins of the user's own, from a folder beside settings.ini."""

import logging
import os
import sys
import threading

import pytest
from streamlink import Streamlink

from gridplayer.utils import streamlink_plugins
from gridplayer.utils.streamlink_plugins import (
    EXAMPLE_NAME,
    SETTING,
    argument_defaults,
    make_plugins_dir,
    session_with_plugins,
    user_plugins,
)
from gridplayer.utils.url_resolve import resolver_streamlink
from gridplayer.utils.url_resolve.resolver_streamlink import StreamlinkResolver
from gridplayer.utils.url_resolve.static import NoResolverPlugin, ResolverFailed

PLUGIN = """
import re
from streamlink.plugin import Plugin, pluginargument, pluginmatcher
from streamlink.stream.http import HTTPStream

@pluginmatcher(re.compile(r"https?://{host}/"))
@pluginargument("quality", default="high")
@pluginargument("token")
class Site(Plugin):
    def _get_streams(self):
        self.title = "{title} " + self.get_option("quality")
        return {{"720p": HTTPStream(self.session, "https://cdn.example/v.mp4")}}

__plugin__ = Site
"""

BAD_PLUGIN = r"""import re
import logging
from streamlink.plugin import Plugin, pluginmatcher
from streamlink.stream.dash import DASHStream
log = logging.getLogger(__name__)
@pluginmatcher(re.compile(r"https?://bad\.example/"))
class Bad(Plugin):
    def _get_streams(self):
        BODY
__plugin__ = Bad
"""


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    modules = set(sys.modules)

    folder = tmp_path / "plugins"
    monkeypatch.setattr(streamlink_plugins, "plugins_dir", lambda: folder)
    monkeypatch.setattr(streamlink_plugins, "_loaded", None)
    monkeypatch.setattr(streamlink_plugins, "_table", None)

    yield folder

    for name in set(sys.modules) - modules:
        if name.startswith("streamlink.plugins."):
            del sys.modules[name]


@pytest.fixture
def switched(monkeypatch):
    def _switched(is_on):
        class _Settings:
            def get(self, key):
                assert key == SETTING
                return is_on

        monkeypatch.setattr(streamlink_plugins, "Settings", _Settings)

    return _switched


@pytest.fixture
def add(folder):
    def _add(name, text=PLUGIN, host="site.example", title="A title"):
        folder.mkdir(exist_ok=True)
        text = text.format(host=host, title=title) if text is PLUGIN else text
        (folder / name).write_text(text, encoding="utf-8")

    return _add


def _errors():
    return {failed.file_name: failed.error for failed in user_plugins().failed}


class TestLoading:
    def test_no_folder_is_no_plugins(self):
        assert user_plugins().plugins == {}
        assert user_plugins().failed == ()

    def test_named_after_their_files(self, add):
        add("one.py")
        add("my-site.py")
        add("notes.txt", "not a plugin")

        assert set(user_plugins().plugins) == {"one", "my-site"}
        assert _errors() == {}

    def test_what_starts_with_an_underscore_is_left_out(self, add):
        add("_shared.py", "raise RuntimeError")

        assert user_plugins() == streamlink_plugins.UserPlugins()

    def test_one_that_fails_does_not_take_the_others_with_it(self, add):
        add("a_syntax.py", "def broken(:\n")
        add("b_raises.py", "\n\nraise KeyError('gone')\n")
        add("c_exits.py", "import sys\nsys.exit(1)\n")
        add("d_import.py", "import no_such_module_at_all\n")
        add("e_empty.py", "")
        add("f_wrong.py", "__plugin__ = object\n")
        add("g_works.py")

        assert set(user_plugins().plugins) == {"g_works"}

        errors = _errors()
        assert "a_syntax.py, line 1" in errors["a_syntax.py"]
        assert errors["b_raises.py"] == "KeyError: 'gone' (line 3)"
        assert errors["c_exits.py"] == "SystemExit: 1 (line 2)"
        assert "no_such_module_at_all" in errors["d_import.py"]
        assert errors["e_empty.py"] is None
        assert errors["f_wrong.py"] is None

    def test_one_that_fails_leaves_streamlinks_own_as_it_was(self, add):
        import streamlink.plugins.twitch as own

        add("twitch.py", "raise RuntimeError")

        assert "twitch.py" in _errors()
        assert sys.modules["streamlink.plugins.twitch"] is own

    def test_loaded_once(self, add):
        add("one.py")

        assert user_plugins() is user_plugins()

    def test_again_once_a_file_changes(self, add, folder):
        add("one.py", title="Old")
        first = user_plugins()

        add("one.py", title="Newer")
        second = user_plugins()
        assert second is not first

        (folder / "one.py").unlink()
        assert user_plugins().plugins == {}

    def test_an_edit_in_the_same_second_is_seen(self, add, folder):
        """The same size too: a .pyc would pass for the one before."""

        for title in ("One", "Two"):
            add("one.py", "class C: pass\n" + PLUGIN.format(host="a", title=title))
            plugin = user_plugins().plugins["one"]
            session = Streamlink(plugins_builtin=False)
            made = plugin(session, "http://a/", argument_defaults(plugin))
            made.streams()

            assert made.get_title() == f"{title} high"

        assert [path.name for path in folder.iterdir()] == ["one.py"]

    def test_an_edit_is_seen_whatever_its_date(self, add, folder):
        """Windows dates two edits a moment apart the same."""

        found = []
        for title in ("One", "Two"):
            add("one.py", title=title)
            os.utime(folder / "one.py", (1, 1))
            found.append(user_plugins())

        assert found[0] is not found[1]

    def test_many_links_at_once_load_them_once(self, add):
        add("one.py")
        found = []
        threads = [
            threading.Thread(target=lambda: found.append(user_plugins()))
            for _ in range(16)
        ]

        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert len({id(each) for each in found}) == 1


class TestTheFolder:
    def test_made_with_an_example_that_is_not_used(self, folder):
        make_plugins_dir()

        assert (folder / EXAMPLE_NAME).is_file()
        assert user_plugins().plugins == {}

    def test_the_example_works_once_it_is_named(self, folder):
        make_plugins_dir()
        (folder / EXAMPLE_NAME).rename(folder / "mysite.py")

        plugin = user_plugins().plugins["mysite"]
        made = plugin(Streamlink(), "https://www.mysite.example/watch/abc")
        assert made.match["id"] == "abc"

    def test_one_there_already_is_left_as_it_is(self, folder):
        folder.mkdir()

        make_plugins_dir()

        assert list(folder.iterdir()) == []


class TestInUse:
    @pytest.fixture(autouse=True)
    def _session(self, monkeypatch):
        """No network settings, and nothing of a link looked up."""

        monkeypatch.setattr(resolver_streamlink, "configure_session", lambda _s: None)
        monkeypatch.setattr(StreamlinkResolver, "is_live", False)

        resolve_url = Streamlink.resolve_url
        monkeypatch.setattr(
            Streamlink,
            "resolve_url",
            lambda self, url: resolve_url(self, url, follow_redirect=False),
        )

    def test_off_nothing_of_the_folder_is_run(self, add, switched, tmp_path):
        ran = tmp_path / "ran"
        add("one.py", f"open({str(ran)!r}, 'w').close()\n")
        switched(False)

        with pytest.raises(NoResolverPlugin):
            StreamlinkResolver("https://site.example/").resolve()

        assert not ran.exists()

    def test_on_a_link_of_its_site_is_opened(self, add, switched):
        add("one.py")
        switched(True)

        resolved = StreamlinkResolver("https://site.example/").resolve()

        # with the option it says it has at its default
        assert resolved.title == "A title high"
        assert list(resolved.streams) == ["720p"]

    def test_it_goes_before_streamlinks_own_of_its_name(self, add, switched):
        add("twitch.py", host="www.twitch.tv")
        switched(True)

        session = session_with_plugins()

        name, plugin, _url = session.resolve_url("https://www.twitch.tv/")
        assert name == "twitch"
        assert plugin is user_plugins().plugins["twitch"]

    def test_streamlinks_own_are_there_all_the_same(self, add, switched):
        add("one.py")
        switched(True)

        session = session_with_plugins()

        name, plugin, _url = session.resolve_url("https://www.twitch.tv/nasa")
        assert name == "twitch"
        assert argument_defaults(plugin) is None

    def test_one_table_serves_every_session(self, add, switched):
        switched(True)
        first = session_with_plugins()
        assert session_with_plugins().plugins is first.plugins

        # till there is another plugin, or they are turned off
        add("one.py")
        second = session_with_plugins()
        assert "one" in second.plugins
        assert "one" not in first.plugins

        switched(False)
        assert "one" not in session_with_plugins().plugins

    def test_many_links_of_streamlinks_own_at_once(self, switched):
        switched(False)
        sites = (
            "https://www.twitch.tv/a",
            "https://vimeo.com/1",
            "https://ok.ru/video/1",
        )
        found = []

        def _look(url):
            found.append(session_with_plugins().resolve_url(url)[0])

        threads = [
            threading.Thread(target=_look, args=(url,))
            for url in sites
            for _ in range(8)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert sorted(set(found)) == ["okru", "twitch", "vimeo"]
        assert len(found) == 24

    @pytest.mark.parametrize(
        ("body", "said"),
        [
            ("return None", "bad.py found no streams"),
            (
                "return {'1080p': DASHStream(self.session, None)}",
                "bad.py found only what can't be played: DASHStream",
            ),
            ("return {}['hls']", "bad.py: KeyError: 'hls' (line 9)"),
            ("raise SystemExit(1)", "bad.py: SystemExit: 1 (line 9)"),
        ],
    )
    def test_what_is_wrong_is_said_of_the_plugin(self, add, switched, body, said):
        """The cell said the link was a web page, or only "'hls'"."""

        add("bad.py", BAD_PLUGIN.replace("BODY", body))
        switched(True)

        with pytest.raises(ResolverFailed) as raised:
            StreamlinkResolver("https://bad.example/").resolve()

        assert str(raised.value.__cause__) == said

    @pytest.mark.parametrize(
        ("level", "is_said"), [("DEBUG", True), ("WARNING", False)]
    )
    def test_what_it_logs_is_in_the_log(
        self, add, switched, monkeypatch, level, is_said
    ):
        monkeypatch.setattr(logging.root, "level", getattr(logging, level))
        add("bad.py", BAD_PLUGIN.replace("BODY", "log.debug('asked the site')"))
        switched(True)

        said = []
        handler = logging.Handler()
        handler.emit = lambda record: said.append(record.getMessage())
        monkeypatch.setattr(logging.root, "handlers", [handler])
        # an earlier level is kept with each logger
        logging.root.manager._clear_cache()

        with pytest.raises(ResolverFailed):
            StreamlinkResolver("https://bad.example/").resolve()

        assert ("asked the site" in said) is is_said
