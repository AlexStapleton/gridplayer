"""What Streamlink's plugins say of a link, as the app takes it."""

import pytest
from streamlink import Streamlink
from streamlink.plugin import Plugin
from streamlink.stream.http import HTTPStream

from gridplayer.utils.url_resolve.resolver_streamlink import StreamlinkResolver
from gridplayer.utils.url_resolve.static import NoResolverPlugin

URL = "https://live.example/one"


class _Plugin(Plugin):
    """Knows the title only once it has fetched the streams, as many do."""

    says = "A channel"
    has_streams = True

    def _get_streams(self):
        if not self.has_streams:
            return None

        self.title = self.says

        return {"720p": HTTPStream(self.session, "https://cdn.example/v.mp4")}


def _resolver(**attributes):
    plugin_class = type("_Plugin", (_Plugin,), attributes)

    resolver = StreamlinkResolver(URL)
    resolver._plugin = plugin_class(Streamlink(), URL)

    return resolver


def test_a_title_known_only_with_the_streams_is_found():
    assert _resolver().title == "A channel"


def test_a_plugin_with_no_title_leaves_the_link():
    assert _resolver(says=None).title == URL


def test_a_plugin_with_no_streams_leaves_it_to_the_next_resolver():
    with pytest.raises(NoResolverPlugin):
        _ = _resolver(has_streams=False).title
