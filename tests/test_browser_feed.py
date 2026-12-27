from gridplayer.models.browser_feed import MAX_MANIFEST_BYTES, FeedInfo, feed_info
from gridplayer.player.managers.active_block import _feed_label

URL = "https://media.example.org/program?secret=trailer"


def test_hls_menu_only_contains_track_properties():
    info = feed_info(
        URL,
        "hls",
        b"""#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,LANGUAGE="fr",NAME="secret",URI="secret.m3u8"
#EXT-X-MEDIA:TYPE=AUDIO,LANGUAGE="en-US",NAME="other"
#EXT-X-STREAM-INF:BANDWIDTH=5000,RESOLUTION=1920x1080
private.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=4000,RESOLUTION=1280x720
other.m3u8""",
    )
    assert info == FeedInfo(heights=(720, 1080), audio=("en-us", "fr"), audio_count=2)
    title = _feed_label("HLS", 1, info)
    assert "720p / 1080p" in title
    assert "en-us" in title
    assert "fr" in title
    assert "secret" not in title
    assert "private" not in title


def test_short_live_window_is_not_a_preview():
    body = b"#EXTM3U\n#EXTINF:3,\nclip.ts\n"
    live = feed_info(URL, "hls", body)
    preview = feed_info(URL, "hls", body + b"#EXT-X-ENDLIST")
    assert live.live
    assert not live.preview
    assert preview.preview
    assert not preview.live
    assert live.priority() < FeedInfo().priority() < preview.priority()
    assert feed_info("https://example.org/trailer.mp4", "file").preview
    assert not feed_info(URL, "file").preview


def test_dash_audio_counts_tracks_not_bitrates():
    info = feed_info(
        URL,
        "dash",
        b"""<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="dynamic">
    <Period><AdaptationSet contentType="audio" lang="es"><Representation/><Representation/></AdaptationSet>
    <AdaptationSet contentType="video"><Representation height="480"/><Representation height="720"/></AdaptationSet>
    </Period></MPD>""",
    )
    assert info == FeedInfo(live=True, heights=(480, 720), audio=("es",), audio_count=1)


def test_untrusted_and_missing_metadata_are_optional():
    for body in [
        b"broken",
        b"<!DOCTYPE MPD><MPD/>",
        b"\xff",
        b"<MPD/>" + bytes(MAX_MANIFEST_BYTES),
    ]:
        assert feed_info(URL, "dash", body) == FeedInfo()
