import atexit
import logging
from functools import cached_property

from streamlink import NoPluginError, PluginError, Streamlink
from streamlink.plugin import Plugin
from streamlink.stream.hls import HLSStream, MuxedHLSStream

from gridplayer.models.stream import (
    HashableDict,
    Stream,
    StreamCookie,
    Streams,
    StreamSessionOpts,
)
from gridplayer.settings import Settings
from gridplayer.utils.network import configure_session
from gridplayer.utils.network_errors import log_failure
from gridplayer.utils.streamlink_plugins import (
    argument_defaults,
    failure_txt,
    is_user_plugin,
    session_with_plugins,
)
from gridplayer.utils.url_resolve.resolver_base import ResolverBase
from gridplayer.utils.url_resolve.site_cookies import cookies_of_session
from gridplayer.utils.url_resolve.static import (
    BadURLException,
    NoResolverPlugin,
    ResolverFailed,
)
from gridplayer.utils.url_resolve.stream_detect import (
    is_hls_live_stream,
    is_http_live_stream,
)


def _lookup(session: Streamlink, url: str):
    # Match normal web URLs directly. Let Streamlink handle redirects and
    # schemes that need normalization.
    if url.startswith(("https://", "http://")):
        match = session.plugins.match_url(url)
        if match:
            return *match, url
    return session.resolve_url(url)


def _release_hls_cache(plugin):
    # Streamlink 8 registers a bound save method for every plugin instance.
    # The built-in HLS lookup is finished. Leave any pending writes alone.
    if type(plugin).__module__ != "streamlink.plugins.hls" or is_user_plugin(
        type(plugin)
    ):
        return
    cache = getattr(plugin, "cache", None)
    save = getattr(cache, "_save", None)
    if (
        getattr(save, "__self__", None) is cache
        and getattr(cache, "_dirty", None) is False
    ):
        atexit.unregister(save)


class StreamlinkResolver(ResolverBase):
    def resolve(self):
        try:
            return super().resolve()
        finally:
            # The relay has its own session. Close the lookup pool even on
            # a plugin miss, without instantiating an unused cached property.
            if session := self.__dict__.get("_session"):
                session.http.close()
            _release_hls_cache(self.__dict__.get("_plugin"))

    @property
    def title(self):
        # many plugins learn it only as they fetch the streams
        _ = self._raw_streams

        return self._plugin.get_title() or self.url

    @cached_property
    def is_live(self):
        best_stream = list(self._raw_streams.values())[-1]

        if isinstance(best_stream, MuxedHLSStream):
            best_stream = best_stream.substreams[0]

        is_live_stream = (
            is_hls_live_stream
            if isinstance(best_stream, HLSStream)
            else is_http_live_stream
        )

        return is_live_stream(
            best_stream.url,
            self._session,
            stream_headers=best_stream.args.get("headers"),
        )

    @property
    def streams(self):
        video_streams = {
            resolution: self._convert_stream(src_stream=stream, is_live=self.is_live)
            for resolution, stream in self._raw_streams_with_video.items()
        }

        audio_only_streams = {
            resolution: self._convert_stream(
                src_stream=stream, is_live=self.is_live, is_audio_only=True
            )
            for resolution, stream in self._raw_streams_audio_only.items()
        }

        return Streams({**video_streams, **audio_only_streams})

    @staticmethod
    def is_able_to_handle(url: str):
        # told as it resolves: a link no plugin knows is followed to where it
        # leads, which is to be done the way the settings say, and only once
        return True

    @cached_property
    def _session(self) -> Streamlink:
        session = session_with_plugins()

        configure_session(session)

        # carried on into every stream's session headers, so the proxy
        # fetches the stream the same way
        session.http.headers.update(self.headers)

        return session

    @cached_property
    def _plugin(self) -> Plugin:
        try:
            _, plugin_class, resolved_url = _lookup(self._session, self.url)
        except NoPluginError as e:
            raise NoResolverPlugin from e

        return plugin_class(
            self._session, resolved_url, options=argument_defaults(plugin_class)
        )

    @property
    def _stream_types(self):
        # vimeo's muxed hls streams are a mess, half of them return 404
        if self._plugin.module == "vimeo":
            return ["hls", "http"]

        return ["hls", "http", "hls-multi"]

    @cached_property
    def _raw_streams(self):
        if is_user_plugin(type(self._plugin)):
            streams = self._streams_of_users_plugin()
        else:
            streams = self._streams_of_plugin()

        self._log.debug(f"Streamlink - {len(streams)} stream(s) found")

        streams.pop("best", None)
        streams.pop("worst", None)

        return streams

    def _streams_of_users_plugin(self):
        """Said of the plugin itself where it goes wrong: whoever wrote it, or
        added it, is the one to do something about it."""

        name = self._plugin.module

        try:
            given = self._plugin.streams(stream_types=[*self._stream_types, "*"])
        except (Exception, SystemExit) as e:
            self._log.warning(f"Plugin {name}.py failed", exc_info=True)
            raise ResolverFailed from BadURLException(failure_txt(name, e))

        streams = {
            quality: stream
            for quality, stream in given.items()
            if stream.shortname() in self._stream_types
        }

        if not streams:
            kinds = sorted({type(stream).__name__ for stream in given.values()})
            said = (
                f"{name}.py found only what can't be played: {', '.join(kinds)}"
                if kinds
                else f"{name}.py found no streams"
            )
            self._log.warning(said)
            raise ResolverFailed from BadURLException(said)

        return streams

    def _streams_of_plugin(self):
        try:
            streams = self._plugin.streams(stream_types=self._stream_types)
        except PluginError as e:
            log_failure(self._log, "Streamlink - plugin error", e, logging.WARNING)
            raise ResolverFailed from e

        if not streams:
            self._log.debug("Streamlink - no streams found")
            raise NoResolverPlugin

        return streams

    @cached_property
    def _raw_streams_with_video(self):
        return {
            resolution: stream
            for resolution, stream in self._raw_streams.items()
            if "audio" not in resolution
        }

    @cached_property
    def _raw_streams_audio_only(self):
        audio_streams = {
            resolution: stream
            for resolution, stream in self._raw_streams.items()
            if "audio" in resolution
        }

        audio_streams.update(self._raw_streams_audio_only_muxed)

        return audio_streams

    @cached_property
    def _raw_streams_audio_only_muxed(self):
        muxed_streams = [
            stream
            for stream in self._raw_streams.values()
            if isinstance(stream, MuxedHLSStream)
        ]

        # ensure that we are extracting unique audio streams
        audio_streams_filter = {}
        for m_stream in muxed_streams:
            for audio_track in m_stream.substreams[1:]:
                audio_streams_filter[audio_track.url] = audio_track

        return {
            f"Audio Only {stream_idx}": stream
            for stream_idx, stream in enumerate(audio_streams_filter.values())
        }

    @property
    def _service_id(self):
        return f"streamlink-{self._plugin.module}"

    def _convert_stream(self, src_stream, is_live: bool, is_audio_only: bool = False):
        if isinstance(src_stream, MuxedHLSStream):
            audio_tracks = Streams(
                {
                    f"Audio {i}": self._convert_stream(
                        src_stream=s, is_live=False, is_audio_only=True
                    )
                    for i, s in enumerate(src_stream.substreams[1:])
                }
            )

            return Stream(
                url=src_stream.substreams[0].url,
                protocol="hls_proxy",
                audio_tracks=audio_tracks,
                session=self._session_opts(src_stream.substreams[0]),
            )

        protocol = src_stream.shortname()

        is_via_streamlink = Settings().get("streaming/hls_via_streamlink")

        if protocol == "hls" and (not is_via_streamlink or not is_live):
            protocol = "hls_proxy"

        return Stream(
            url=src_stream.url,
            protocol=protocol,
            is_audio_only=is_audio_only,
            language=_stream_media(src_stream, "language"),
            is_original_language=bool(_stream_media(src_stream, "default")),
            session=self._session_opts(src_stream),
        )

    @cached_property
    def _site_cookies(self) -> tuple[StreamCookie, ...]:
        return cookies_of_session(self._session)

    def _session_opts(self, src_stream) -> StreamSessionOpts:
        """What the proxy fetches the stream with: the session's headers, and
        over them those the plugin gave the stream itself, such as the
        referrer its host asks for."""

        headers = self._session.http.headers.copy()
        headers.update(src_stream.args.get("headers") or {})

        return StreamSessionOpts(
            service=self._service_id,
            session_headers=HashableDict(headers),
            cookies=self._site_cookies,
        )


def _stream_media(src_stream, attribute: str):
    """What the master playlist said about this rendition, if anything.

    A substream keeps a reference to the playlist it was listed in, which
    is the only place its #EXT-X-MEDIA entry survives. DEFAULT=YES is the
    nearest thing HLS has to naming an original: it is the rendition to
    play when the viewer asked for nothing in particular.
    """

    multivariant = getattr(src_stream, "multivariant", None)

    if multivariant is None:
        return None

    return next(
        (
            getattr(media, attribute, None)
            for media in multivariant.media
            if media.uri and media.uri == src_stream.url
        ),
        None,
    )
