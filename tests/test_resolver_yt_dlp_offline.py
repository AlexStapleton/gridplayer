"""A channel that isn't live is told as that, whatever words the site has for it."""

import contextlib

import pytest
from yt_dlp import YoutubeDL
from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, UserNotLive

from gridplayer.utils.url_resolve import resolver_yt_dlp
from gridplayer.utils.url_resolve.resolver_yt_dlp import YoutubeDLResolver
from gridplayer.utils.url_resolve.static import ResolverFailed, StreamOfflineError


@pytest.fixture
def read(mocker):
    """Reads a link to a site that fails with the error given."""

    def _read(error):
        class _ChannelIE(InfoExtractor):
            _VALID_URL = r"https://live\.example/(?P<id>\w+)"

            def _real_extract(self, url):
                raise error

        def _youtube_dl(params):
            ydl = YoutubeDL({**params, "quiet": True}, auto_init=False)
            ydl.add_info_extractor(_ChannelIE())
            return ydl

        mocker.patch.object(resolver_yt_dlp, "YoutubeDL", _youtube_dl)

        return YoutubeDLResolver("https://live.example/one")._video_info

    mocker.patch.object(
        resolver_yt_dlp, "ytdl_cookies", return_value=contextlib.nullcontext({})
    )
    mocker.patch.object(resolver_yt_dlp, "ytdl_network_opts", return_value={})
    mocker.patch.object(resolver_yt_dlp, "ytdl_js_runtimes", return_value={})

    return _read


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(UserNotLive(video_id="one"), id="yt-dlp's own error"),
        pytest.param(UserNotLive("Nobody home"), id="in the site's words"),
        pytest.param(ExtractorError("Stream is offline", expected=True), id="said so"),
    ],
)
def test_a_channel_not_live_is_offline(read, error):
    with pytest.raises(StreamOfflineError):
        read(error)


def test_any_other_failure_is_not(read):
    with pytest.raises(ResolverFailed):
        read(ExtractorError("Sign in to watch", expected=True))
