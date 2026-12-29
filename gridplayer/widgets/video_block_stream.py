"""What a video block plays of a link with several streams: which rung of
the quality ladder, fitted to the pane or picked by hand, in which of the
languages it is dubbed into, and handed to the stream proxy with what it
needs to fetch it again; and reloading a live one every so often.

The tracks of whatever was loaded are the audio part's (see AudioControl);
a dub served as a ladder of its own is here, as it takes a reload.
"""

import dataclasses
import re
import sys
import time
from itertools import count
from urllib.parse import urlsplit

from PyQt6.QtCore import QTimer

from gridplayer.dialogs.input_dialog import QCustomSpinboxInput
from gridplayer.models import performance
from gridplayer.models.audio_selection import (
    AudioDefault,
    AudioLanguage,
    AudioPreferred,
)
from gridplayer.models.playback_stats import (
    TRANSPORTS,
    VIDEO_CODECS,
    QualityPressure,
    safe_format_id,
)
from gridplayer.models.resolver_patterns import (
    ResolverPattern,
    ResolverPatterns,
    ResolverPatternType,
)
from gridplayer.models.stream import (
    STANDING_QUALITIES,
    STREAM_QUALITY_AUTO,
    STREAM_QUALITY_BEST,
    HashableDict,
    StreamOrigin,
    Streams,
    short_quality_name,
)
from gridplayer.params.static import MAX_RELOAD_MIN, URLResolver
from gridplayer.settings import Settings
from gridplayer.utils.list_errors import ReadErrorKind
from gridplayer.utils.qt import translate
from gridplayer.utils.video_errors import ProxyFailure, proxy_error
from gridplayer.version import __version__
from gridplayer.vlc_player.static import MediaInput, StreamAudio
from gridplayer.widgets.video_block_guards import (
    VideoBlockPart,
    only_initialized,
    only_live,
    only_streamable,
)

# a pane that has to sit still for an hour before following its size is
# as good as one that never follows it at all
MAX_QUALITY_ADAPT_DELAY_S = 3600

# what a live manifest's picture is picked for in a pane not shown yet
HIDDEN_PANE_HEIGHT_PX = 720
_LOOKUPS = count(1)
_TILES = count(1)


class StreamControl(VideoBlockPart):
    def __init__(self, block):
        super().__init__(block)

        # the proxy's URLs of the stream, for what it was told fetching them,
        # and from when
        self._proxied_urls: tuple[str, ...] = ()
        self._loaded_at = 0.0
        self._last_sample = None
        self.fallback = ""
        self.tile_number = next(_TILES)
        self.lookup_number = 0
        self._alternate_quality = None
        self._startup_limit = 0
        self._alternate_audio = None
        self.failed_track = ""
        self.failed_status = None
        self.refused_track = ""
        self.refused_height = None
        self.renewal_result = ""
        self.refused_codec = None
        self.refused_format = None
        self.pending_resolver = None
        self.forced = None
        self.interactive = False
        self.attempts = []
        self.transport = ""
        self.rule_number = None
        self._segment_timer = QTimer(block)
        self._segment_timer.timeout.connect(self._check_segment)

        # the proxy's URL of the sound, where the driver opens it apart
        self._sound_url: str | None = None

        # what was loaded, as opposed to what was asked for
        self._quality_playing = None
        self.browser_source = ""
        self.browser_feeds = ()
        self.browser_details = {}
        self._alternates = ()
        self._pending_auto = None
        self.auto_feed = ""
        self.first_frame_ms = None
        self._opening_at = None
        self.browser_feed = ""
        self.selected_feed = ""
        self._feed_page = None
        self._audio_language_playing = None

        # whether what plays is opened by VLC's adaptive demuxer, the one
        # that turns seeks down; see SEEK_RETRIES in video_block
        self.is_adaptive = False

        self._pressure = QualityPressure()
        self._pressure_heights: set[int] = set()
        self._pressure_timer = QTimer(block)
        self._pressure_timer.timeout.connect(self._sample_pressure)
        self._adapt_timer = QTimer(block)
        self._adapt_timer.setSingleShot(True)
        self._adapt_timer.timeout.connect(self._adapt)

        self._reload_timer = QTimer(block)
        self._reload_timer.timeout.connect(block.reload)

    def stop_adapting(self):
        """Fit the stream to the pane no more: it is about to be loaded
        afresh, or let go of."""

        self._segment_timer.stop()
        self._adapt_timer.stop()
        self._pressure_timer.stop()

    def _check_segment(self):
        block = self._block
        if block.is_closing or block.is_error or block.is_stopped:
            self._segment_timer.stop()
            return
        if block.is_video_initialized and self._segment_timer.interval() != 2000:
            self._segment_timer.setInterval(2000)
        failure = self.proxy_failure()
        if failure and failure.media_format:
            self._segment_timer.stop()
            block.status.last_error = proxy_error(failure)
            block.network_error()

    def release_streams(self):
        if not self._proxied_urls:
            return
        self._last_sample = self.segment_sample()
        for url in self._proxied_urls:
            self._block._ctx.commands.release_stream(url)
        self._proxied_urls = ()
        self._sound_url = None

    def segment_sample(self):
        if self.transport in {"hls", "hls_proxy"} and self._proxied_urls:
            return self._block._ctx.commands.stream_sample(self._proxied_urls[0])
        return self._last_sample

    def note_fallback(self, reason):
        if not self.fallback:
            self.fallback = reason

    def begin_resolution(self, page):
        self.release_streams()
        self._last_sample = None
        self.lookup_number = next(_LOOKUPS)
        self._alternate_quality = None
        self._startup_limit = 0
        self._alternate_audio = None
        self.failed_track = ""
        self.failed_status = None
        self.refused_track = ""
        self.refused_height = None
        self.renewal_result = ""
        self.refused_codec = None
        self.refused_format = None
        self.first_frame_ms = None
        self.auto_feed = ""
        self._alternates = ()
        if self._pending_auto and self._pending_auto[0] == page:
            _, self.auto_feed, self._alternates = self._pending_auto
        else:
            self._opening_at = time.monotonic()
            self._block.buffering.stalls = 0
            self.fallback = ""
            self.attempts = []
        self._pending_auto = None
        self.transport = ""
        self.forced = None
        self.interactive = False
        if self.pending_resolver and self.pending_resolver[0] == page:
            _, self.forced, self.interactive = self.pending_resolver
        self.pending_resolver = None
        self.rule_number = None
        if not self.forced and page.startswith(("http://", "https://")):
            rules = Settings().get("streaming/resolver_patterns")
            self.rule_number = next(
                (i for i, r in enumerate(rules, 1) if r.is_match(page)), None
            )

    def note_picture(self):
        if self._opening_at is not None and self.first_frame_ms is None:
            self.first_frame_ms = round((time.monotonic() - self._opening_at) * 1000)
            if self._block.youtube_id and self.refused_track:
                self._block._log.warning(
                    "YouTube first picture after fallback lookup=%d tile=%d height=%s elapsed_ms=%d",
                    self.lookup_number,
                    self.tile_number,
                    Streams.height_of(self._quality_playing),
                    self.first_frame_ms,
                )

    def browser_resolved(self, video):
        self.browser_source = video.browser_source
        self.browser_feeds = video.browser_feeds
        self.browser_feed = video.browser_feed
        self.browser_details = video.browser_details
        if not self.auto_feed:
            self._alternates = video.browser_alternates

    def _same_height_encoding(self, ladder, current, height):
        candidates = []
        for name, stream in ladder.video_streams.items():
            if (
                ladder.height_of(name) != height
                or stream.protocol not in {"http", "http_hls"}
                or stream.url == current.url
                or stream.language != current.language
                or not stream.video_codec
                or stream.video_codec == current.video_codec
                or name == self._quality_playing
            ):
                continue
            if current.format_id and current.format_id == stream.format_id:
                continue
            if current.audio_tracks:
                if not stream.audio_tracks:
                    continue
                language = (
                    self._with_audio_language(current).audio_tracks.best[1].language
                )
                if (
                    self._with_audio_language(stream).audio_tracks.best[1].language
                    != language
                ):
                    continue
            candidates.append(name)
        if not candidates:
            return None
        if performance.hardware() == "UHD 620":
            supported = [
                name
                for name in candidates
                if ladder[name].video_codec not in {"av01", "av1"}
            ]
            candidates = supported or candidates
        # Whole-tile retries re-resolve the page. Spread their existing
        # alternate attempts over distinct codecs before repeating one.
        by_codec = {}
        remaining = []
        seen = set()
        for name in candidates:
            stream = ladder[name]
            identity = stream.format_id or stream.url
            if identity in seen:
                continue
            seen.add(identity)
            if stream.video_codec in by_codec:
                remaining.append(name)
            else:
                by_codec[stream.video_codec] = name
        choices = [*by_codec.values(), *remaining]
        retries = self._block.recovery.retries
        index = retries % len(choices) if type(retries) is int else 0
        self._block._log.warning(
            "YouTube lookup=%d height=%d alternate codecs=%d formats=%d choice=%d",
            self.lookup_number,
            height,
            len(by_codec),
            len(choices),
            index + 1,
        )
        return choices[index]

    def _retry_sound(self, current, wanted):
        """MPV may show the first picture while its separate sound fails."""
        if (
            self._alternate_audio is not None
            or not current.audio_tracks
            or time.monotonic() - self._loaded_at > 15
            or self._block.is_seek_on_its_way
        ):
            return False
        tracks = self._with_audio_language(current).audio_tracks
        _, refused = tracks.best
        # Renewal is shared by both tracks. Use the new audio URLs without
        # replacing a working picture or changing the language mid-load.
        block = self._block
        renewed = block._ctx.commands.renewed_streams(self._sound_url)
        if isinstance(renewed, Streams) and self._quality_playing in renewed:
            fresh = renewed[self._quality_playing]
            if (
                fresh.audio_tracks
                and fresh.format_id == current.format_id
                and fresh.video_codec == current.video_codec
                and fresh.language == current.language
            ):
                tracks = fresh.audio_tracks
                self.renewal_result = "Refreshed formats"
        for name, audio in reversed(tracks.items()):
            if (
                audio.language != refused.language
                or audio.url == refused.url
                or (refused.format_id and refused.format_id == audio.format_id)
            ):
                continue
            self._alternate_audio = (name, audio)
            self.note_fallback("Alternate audio after HTTP 403")
            block._log.warning(
                "YouTube lookup=%d trying alternate audio format=%s replacement=%s",
                self.lookup_number,
                safe_format_id(refused.format_id) or "unknown",
                safe_format_id(audio.format_id) or "unknown",
            )
            self.stop_adapting()
            block.reset(is_link_kept=True)
            block.status.last_error = None
            self.load_quality(wanted, keep_picture=True)
            return True
        self._block._log.warning(
            "YouTube lookup=%d no alternate audio in selected language",
            self.lookup_number,
        )
        return False

    def try_startup_alternative(self) -> bool:
        """A renewed YouTube video or separate audio file failed at startup.

        Start a new player for a different file. Never splice the lower
        representation into a range request or change a named quality.
        """
        block = self._block
        if (
            not block.youtube_id
            or block.is_live
            or block.is_closing
            or block.is_stopped
            or self.transport not in {"http", "http_hls"}
        ):
            return False
        failure = self.proxy_failure()
        if failure is None or failure.status != 403:
            return False

        # MPV can already have displayed video when it reports missing sound.
        sound = self.sound_failure()
        if sound is None and (
            self.first_frame_ms is not None
            or (self._startup_limit and self._alternate_quality)
        ):
            return False
        ladder = self.ladder
        if self._quality_playing not in ladder.video_streams:
            return False
        if sound is not None and sound.status != 403:
            return False
        track = "audio" if sound is not None else "video"
        height = ladder.height_of(self._quality_playing)
        current = ladder[self._quality_playing]
        # Keep the original failure in the report across player restarts.
        if not self.refused_track:
            self.refused_track = track
            self.refused_height = height
            if sound is None:
                self.refused_codec = current.video_codec
                self.refused_format = current.format_id
        wanted = block.video_params.stream_quality
        block._log.warning(
            "YouTube HTTP 403 lookup=%d track=%s height=%s %s",
            self.lookup_number,
            track,
            height,
            self._youtube_details(),
        )
        if not height or wanted not in {STREAM_QUALITY_AUTO, STREAM_QUALITY_BEST}:
            return False
        if sound is not None:
            return self._retry_sound(current, wanted)
        renewed = block._ctx.commands.renewed_streams(self._proxied_urls[0])
        if isinstance(renewed, Streams) and renewed:
            self.renewal_result = "Refreshed formats"
            ladder = renewed.for_language(self.audio_language)
        else:
            self.renewal_result = "Original formats"
        alternate = None
        if not self._alternate_quality:
            alternate = self._same_height_encoding(ladder, current, height)
        if alternate:
            self._alternate_quality = alternate
            self.note_fallback("Same resolution after HTTP 403")
        elif self._startup_limit:
            block._log.warning(
                "YouTube lookup=%d no alternate encoding at height=%d",
                self.lookup_number,
                height,
            )
            return False
        else:
            lower = max((h for h in ladder.heights if h < height), default=0)
            if not lower:
                block._log.warning(
                    "YouTube lookup=%d no lower video height (%s)",
                    self.lookup_number,
                    self.renewal_result,
                )
                return False
            self._startup_limit = lower
            self._alternate_quality = None
            self.note_fallback("Lower quality after HTTP 403")
        if isinstance(renewed, Streams) and renewed:
            block.streams = renewed
        self.stop_adapting()
        block.reset(is_link_kept=True)
        block.status.last_error = None
        self.load_quality(wanted)
        block._log.warning(
            "YouTube lookup=%d trying %s height=%s (%s) %s",
            self.lookup_number,
            "alternate encoding" if alternate else "lower quality",
            ladder.height_of(self._quality_playing),
            self.renewal_result,
            self._youtube_details(),
        )
        return True

    def _youtube_details(self):
        """Summarize one load without copying page, format labels or HTTP data."""
        block = self._block
        selected = (
            block.streams[self._quality_playing]
            if self._quality_playing in block.streams
            else None
        )
        codec = selected.video_codec if selected else None
        itag = safe_format_id(selected.format_id) if selected else None
        mode = block.video_params.stream_quality
        retry = block.recovery.retries
        version = getattr(sys.modules.get("yt_dlp.version"), "__version__", "")
        return (
            f"tile={self.tile_number} retry={retry if type(retry) is int else 0} "
            f"mode={mode if mode in (STREAM_QUALITY_AUTO, STREAM_QUALITY_BEST) else 'manual'} "
            f"format={itag or 'unknown'} codec={codec if codec in VIDEO_CODECS else 'unknown'} "
            f"transport={self.transport if self.transport in TRANSPORTS else 'unknown'} "
            f"separate_audio={self._sound_url is not None} "
            f"app={__version__} yt_dlp={version if re.fullmatch(r'[0-9.]{1,32}', version) else 'unknown'}"
        )

    def note_youtube_failure(self):
        """Snapshot the final response before cleanup releases the proxy URLs."""
        if not self._block.youtube_id or not self.transport:
            return
        failure = self.proxy_failure()
        kind = "no_proxy_error"
        self.failed_status = None
        self.failed_track = ""
        if failure is not None:
            self.failed_track = "audio" if failure is self.sound_failure() else "video"
            self.failed_status = (
                failure.status if isinstance(failure.status, int) else None
            )
            kind = "http" if self.failed_status else "other"
            if isinstance(failure.kind, ReadErrorKind):
                kind = failure.kind.name.lower()
            elif failure.media_format:
                kind = "incompatible_segment"
        self._block._log.warning(
            "YouTube playback failed lookup=%d height=%s track=%s status=%s "
            "kind=%s first_frame_ms=%s load_ms=%d %s",
            self.lookup_number,
            Streams.height_of(self._quality_playing),
            self.failed_track or "unknown",
            self.failed_status or "unavailable",
            kind,
            self.first_frame_ms if self.first_frame_ms is not None else "none",
            round((time.monotonic() - self._loaded_at) * 1000),
            self._youtube_details(),
        )

    def try_next_feed(self):
        """Move forward only through the original, bounded Auto choices."""
        block = self._block
        if (
            not self._alternates
            or self.first_frame_ms is not None
            or self.selected_feed
            or block.is_closing
            or block.is_stopped
        ):
            return False
        page = str(block.video_params.uri)
        if self._feed_page != page:
            return False
        self.note_fallback(
            "Incompatible segment"
            if block.status.last_error
            and block.status.last_error.manual_retry_only
            and self.transport
            else "Feed failed"
        )
        self._pending_auto = (page, self._alternates[0], self._alternates[1:])
        if self.forced == URLResolver.BROWSER:
            self.pending_resolver = (page, self.forced, False)
        block.reload()
        return True

    def retry_with(self, resolver, interactive=False):
        page = str(self._block.video_params.uri)
        if not page.startswith(("http://", "https://")):
            return
        self.selected_feed = ""
        self.browser_feeds = ()
        self.browser_feed = ""
        self.pending_resolver = (page, URLResolver(resolver), interactive)
        self._block.reload()

    def trusted_host(self):
        try:
            page = urlsplit(str(self._block.video_params.uri))
            host = page.hostname or ""
        except ValueError:
            return ""
        if page.scheme not in ("http", "https") or any(c in host for c in "*?[]"):
            return ""
        return host

    def remember_browser(self, host):
        if not host or host != self.trusted_host():
            return
        setting = "streaming/resolver_patterns"
        rule = ResolverPattern(
            pattern=host,
            pattern_type=ResolverPatternType.WILDCARD_HOST,
            resolver=URLResolver.BROWSER,
        )
        rules = Settings().get(setting)
        Settings().set(
            setting, ResolverPatterns([rule, *(r for r in rules if r != rule)])
        )
        self.retry_with(URLResolver.BROWSER)

    def show_statistics(self):
        from gridplayer.dialogs.playback_stats import PlaybackDialog

        dialog = self._block.findChild(PlaybackDialog)
        if dialog is None:
            dialog = PlaybackDialog(self._block)
        dialog.show()
        dialog.raise_()

    @property
    def pressure_limit(self):
        return self._pressure.limit

    def watch_pressure(self):
        self._pressure_timer.stop()
        block = self._block
        # Rebuild only on a new load, including changes of feed or language.
        # Polling should not filter the entire stream list every two seconds.
        self._pressure_heights = set()
        if (
            Settings().get("streaming/auto_pressure")
            and block.video_params
            and block.video_params.stream_quality == STREAM_QUALITY_AUTO
            and block.streams
        ):
            self._pressure_heights = self.ladder.heights
        if len(self._pressure_heights) < 2:
            self._pressure = QualityPressure()
            return
        self._pressure.reset_samples()
        self._pressure_timer.start(2000)

    def _sample_pressure(self):
        block = self._block
        if (
            block.is_closing
            or not block.is_video_initialized
            or block.is_error
            or block.is_stopped
            or block.video_params.is_paused
            or block.sync.is_held
            or block._is_state_change_in_progress
            or self._adapt_timer.isActive()
            or block.video_params.stream_quality != STREAM_QUALITY_AUTO
        ):
            self._pressure.reset_samples()
            return
        stats = block.video_driver.video_driver.playback_stats()
        if self._pressure.update(
            stats.dropped,
            block.buffering.is_waiting,
            self._pressure_heights,
            Streams.height_of(self._quality_playing),
        ):
            block._log.info("Auto quality backoff height=%d", self._pressure.limit)
            self._adapt()

    def proxy_failure(self) -> ProxyFailure | None:
        failures = [
            failure
            for failure in map(
                self._block._ctx.commands.stream_failure, self._proxied_urls
            )
            # what it was told fetching it this time, not before
            if isinstance(failure, ProxyFailure) and failure.at >= self._loaded_at
        ]

        return max(failures, key=lambda failure: failure.at, default=None)

    def sound_failure(self) -> ProxyFailure | None:
        """What the proxy was told fetching the sound opened apart, since it
        loaded, once asking again with the link renewed was no better either.

        The player says nothing of it: MPV plays the picture on, silent.
        """

        if self._sound_url is None:
            return None

        failure = self._block._ctx.commands.stream_failure(self._sound_url)

        if isinstance(failure, ProxyFailure) and failure.at >= self._loaded_at:
            return failure

        return None

    def feed_for(self, page):
        if self._feed_page != page:
            self._pressure = QualityPressure()
            self._feed_page = page
            self.selected_feed = ""
            self.browser_feeds = ()
            self.browser_details = {}
            self.browser_feed = ""
        return self.selected_feed or self.auto_feed

    def switch_feed(self, key):
        if key != self.selected_feed or self._block.is_error:
            self._pressure = QualityPressure()
            self.selected_feed = key
            if self.forced == URLResolver.BROWSER:
                self.pending_resolver = (
                    str(self._block.video_params.uri),
                    self.forced,
                    False,
                )
            self._block.reload()

    def quality_detail(self) -> str:
        """The stream picked, of a link with several.

        A link with one stream has nothing to pick, and what its one
        stream is called ("generic", "[0]", "9300k") is no news to anyone.
        The Quality menu is left out for it on the same grounds.
        """

        details = []
        if self.browser_source:
            details.append(f"Playwright · {self.browser_source}")
        if len(self._block.streams) > 1 and self._quality_playing:
            details.append(short_quality_name(self._quality_playing))
        return " · ".join(details)

    @only_streamable
    def adapt_delay_dialog(self):
        delay_sec = QCustomSpinboxInput.get_int(
            parent=self._block.parent(),
            title=translate(
                "Dialog - Set quality adapt delay", "Set quality adapt delay", "Header"
            ),
            initial_value=self._block.video_params.quality_adapt_delay_sec,
            _min=1,
            _max=MAX_QUALITY_ADAPT_DELAY_S,
        )

        self.set_adapt_delay(delay_sec)

    @only_streamable
    def set_adapt_delay(self, delay_sec):
        self._block.video_params.quality_adapt_delay_sec = delay_sec

        # a pane already waiting was counting to the old delay
        if self._adapt_timer.isActive():
            self._adapt_timer.start(self._adapt_delay_ms)

    @only_streamable
    def get_adapt_delay(self):
        return "{} {}".format(
            self._block.video_params.quality_adapt_delay_sec,
            #: word it so it fits any number: the app has no plural forms
            translate("Quality Adapt Delay", "second(s)"),
        )

    @only_initialized
    @only_live
    def reload_timer_dialog(self):
        time_min = QCustomSpinboxInput.get_int(
            parent=self._block.parent(),
            title=translate(
                "Dialog - Set auto reload timer", "Set auto reload timer", "Header"
            ),
            special_text=translate("Auto Reload Timer", "Disabled"),
            initial_value=self._block.video_params.auto_reload_timer_min,
            _min=0,
            _max=MAX_RELOAD_MIN,
        )

        self.set_reload_timer(time_min)

    @only_initialized
    @only_live
    def set_reload_timer(self, time_min):
        self._block.video_params.auto_reload_timer_min = time_min

        time_ms = time_min * 60 * 1000

        if time_ms == 0:
            self._reload_timer.stop()
            self._reload_timer.setInterval(0)
            return

        self._reload_timer.setInterval(time_ms)
        self._reload_timer.start()

    @only_initialized
    @only_live
    def get_reload_timer(self):
        if self._block.video_params.auto_reload_timer_min == 0:
            return translate("Auto Reload Timer", "Disabled")

        return "{} {}".format(
            self._block.video_params.auto_reload_timer_min,
            #: word it so it fits any number: the app has no plural forms
            translate("Auto Reload Timer", "minute(s)"),
        )

    @property
    def audio_language_playing(self) -> str | None:
        """Which of the languages on offer the rung on screen was loaded for."""

        return self._audio_language_playing

    @property
    def _language_variants(self) -> Streams:
        """Where this video's languages live, out of the two places they can.

        A site either dubs a video by handing back the whole ladder once
        per language, or by offering one ladder and several audio tracks
        to pair with it. Either way it is a set of streams that differ in
        nothing but the language of their sound.
        """

        if not self._block.streams:
            return Streams()

        if self._block.streams.is_multilingual:
            return self._block.streams

        audio_tracks = next(
            (
                stream.audio_tracks
                for _, stream in self._block.streams.items()
                if stream.audio_tracks
            ),
            None,
        )

        return audio_tracks or Streams()

    @property
    def audio_language_options(self) -> tuple[str, ...]:
        """The languages this video is dubbed into, as the site offered them."""

        return self._language_variants.languages

    @property
    def audio_language(self) -> str | None:
        """Which language this video plays, out of the several it is dubbed into.

        Nothing to choose between leaves this empty, and so does a video
        whose sound names no language at all.
        """

        return self._language_among(self._language_variants)

    def _language_among(self, variants: Streams) -> str | None:
        """Which of these languages the sound asked for comes to."""

        if not variants.is_multilingual:
            return None

        selection = self._block.video_params.audio_selection

        if isinstance(selection, AudioLanguage) and selection.tag in variants.languages:
            return selection.tag

        if isinstance(selection, AudioDefault):
            # the languages asked for do not apply to the video's own sound,
            # which is the language it was made in
            return variants.language_for("")

        return variants.language_for(self._block.video_params.audio_languages)

    @property
    def preferred_audio_language(self) -> str | None:
        """Which language the preference alone would settle on.

        What is playing may be a pick made by hand instead, so this is the
        only way to say what going back to the preference would give.
        """

        return self._language_variants.language_for(
            self._block.video_params.audio_languages
        )

    @property
    def ladder(self) -> Streams:
        """The rungs this video may switch between, all in the one language."""

        return self._block.streams.for_language(self.audio_language)

    @only_streamable
    def set_audio_language(self, language: str | None):
        """Play the same video in another one of the languages it is dubbed into.

        The ladder is a different one per language, so the rung has to be
        found again; asking for the one playing now finds the same size.
        """

        self._block.video_params.audio_selection = (
            AudioPreferred() if language is None else AudioLanguage(tag=language)
        )

        self._block._log.debug(
            f"Set audio language {language},"
            f" resolved to {self.audio_language},"
            f" playing {self._audio_language_playing}"
        )

        self.follow_audio_language()

    def follow_audio_language(self):
        """Put the sound asked for into effect, in whichever dub it calls for.

        A dubbed stream is served one language at a time, so another one
        means fetching the ladder again rather than reaching for a track
        that was never handed over.
        """

        if (
            not self._block.streams
            or self.audio_language == self._audio_language_playing
        ):
            # the rung on screen already carries it, so there is nothing to
            # reload -- but the sound may have been switched off since it
            # was loaded, and asking for a language means wanting it
            self._block.audio.apply_wanted_track()
            return

        # the pane is about to be reloaded anyway, and on a ladder that no
        # longer holds the rung the timer was comparing against
        self._adapt_timer.stop()

        self._block.reset(is_link_kept=True)

        self.load_quality(self._block.video_params.stream_quality)

    @only_streamable
    def switch_quality(self, quality: str):
        if quality == self._block.video_params.stream_quality:
            return

        self._startup_limit = 0
        self._alternate_audio = None
        self._alternate_quality = None
        # picking a rung by hand calls off whatever the pane was about to do
        self._adapt_timer.stop()

        self._block.reset(is_link_kept=True)

        self.load_quality(quality)

    @property
    def quality_playing(self) -> str | None:
        """Which rung of the ladder is on screen, as opposed to what was asked."""

        return self._quality_playing

    def load_quality(self, wanted_quality: str, *, keep_picture=False):
        is_auto = wanted_quality == STREAM_QUALITY_AUTO

        ladder = self.ladder

        self._audio_language_playing = self.audio_language

        limit = self.auto_height_limit if is_auto else 0
        if keep_picture:
            quality = self._quality_playing
            stream = ladder[quality]
        elif is_auto:
            quality, stream = performance.fit(
                ladder, self.performance_profile, self.pane_height_px, limit
            )
        else:
            quality, stream = ladder.by_quality(wanted_quality)
            if wanted_quality == STREAM_QUALITY_BEST and self._startup_limit:
                # Best uses the last (highest ranked) format at this height.
                # Auto's pane fitting takes the first, cheapest match instead.
                for name, candidate in reversed(ladder.video_streams.items()):
                    if ladder.height_of(name) == self._startup_limit:
                        quality, stream = name, candidate
                        break
                else:
                    quality, stream = ladder.fit_to_height(
                        self._startup_limit, self._startup_limit
                    )

        if self._alternate_quality in ladder and wanted_quality in {
            STREAM_QUALITY_BEST,
            STREAM_QUALITY_AUTO,
        }:
            quality = self._alternate_quality
            stream = ladder[quality]

        # a standing instruction outlives the rung it picked, where a rung
        # chosen by name is kept as the name it was chosen by
        self._block.video_params.stream_quality = (
            wanted_quality if wanted_quality in STANDING_QUALITIES else quality
        )
        self._quality_playing = quality

        # switching quality resets the block, which leaves it without a driver
        self._block._ensure_video_driver()

        stream = self._block.driver_class.stream_to_play(
            stream,
            max_height=self._live_height_cap(is_auto, limit),
            languages=self._languages_asked(),
        )

        if self.browser_source:
            self._block._log.info(
                "Playwright %s: driver=%s transport=%s tile_height=%d auto=%s limit=%d renditions=%d",
                self.browser_source,
                self._block.driver_class.__name__,
                stream.protocol,
                self.pane_height_px,
                is_auto,
                limit,
                len(ladder),
            )

        stream_audio = None
        previous_urls = self._proxied_urls

        if stream.protocol == "direct":
            url = stream.url
            self._proxied_urls = ()
            self._sound_url = None
        else:
            stream = self._with_audio_language(stream)
            if stream.audio_tracks and self._alternate_audio is not None:
                name, audio = self._alternate_audio
                if keep_picture:
                    stream = dataclasses.replace(
                        stream, audio_tracks=Streams({name: audio})
                    )
                elif name in stream.audio_tracks:
                    candidate = stream.audio_tracks[name]
                    if (
                        candidate.format_id == audio.format_id
                        and candidate.language == audio.language
                    ):
                        stream = dataclasses.replace(
                            stream, audio_tracks=Streams({name: candidate})
                        )
            url, stream_audio = self._add_to_proxy(self._with_origin(stream, quality))

        # Keep the previous registration until both new tracks are ready.
        for previous in previous_urls:
            self._block._ctx.commands.release_stream(previous)

        self._last_sample = None
        self.transport = stream.protocol
        if self.transport in {"hls", "hls_proxy"}:
            self._segment_timer.start(500)
        self._loaded_at = time.monotonic()

        self.is_adaptive = (
            stream.is_adaptive and self._block.driver_class.has_adaptive_demuxer
        )

        self._block.status.show_opening()

        # a new player: the site's subtitle picked goes in with the video
        self._block.subtitles.take_files_for_load()

        self._block.send_load(
            MediaInput(
                uri=url,
                is_live=self._block.is_live,
                is_audio_only=stream.is_audio_only,
                video_codec=stream.video_codec,
                is_adaptive=self.is_adaptive,
                size=self._block.size_tuple,
                video=self._block.video_params,
                # the proxy fetches the rest with them already
                http_headers=(
                    self._block._item_headers if stream.protocol == "direct" else {}
                ),
                stream_audio=stream_audio,
                selected_subtitle_slaves=self._block.subtitles.selected_slave_uris,
                has_fragmented_file=stream.has_fragmented_file,
                is_proxied=stream.protocol != "direct",
                list_aspect_ratio=self._block.list_aspect_ratio,
                list_crop_ratio=self._block.list_crop_ratio,
                fill_limit=self._block.view.fill_limit,
            )
        )

    @property
    def performance_profile(self):
        return Settings().get("streaming/performance_profile")

    @property
    def auto_height_limit(self) -> int:
        fixed = max(0, Settings().get("streaming/auto_max_height"))
        limit = performance.height_limit(
            self.performance_profile, fixed, self._pressure.limit
        )
        if self._startup_limit:
            return min(limit or self._startup_limit, self._startup_limit)
        return limit

    def _live_height_cap(self, is_auto: bool, limit: int = 0) -> int:
        """How tall a picture to pick of a live manifest, which offers one rung
        for all its sizes: on Auto, the pane's, taken once as it loads; a pane not
        shown yet, which is 0 tall, a middling size rather than the tallest."""

        if not is_auto:
            return 0

        height = (
            performance.target_height(self.performance_profile, self.pane_height_px)
            or HIDDEN_PANE_HEIGHT_PX
        )
        return min(height, limit) if limit else height

    def _languages_asked(self) -> str:
        """The languages to pick the sound of a live manifest by, as typed in the
        settings: the one chosen for this video, none for its own sound."""

        selection = self._block.video_params.audio_selection

        if isinstance(selection, AudioLanguage):
            return selection.tag

        if isinstance(selection, AudioDefault):
            return ""

        return self._block.video_params.audio_languages

    def _add_to_proxy(self, stream) -> tuple[str, StreamAudio | None]:
        """The link to play, and the sound's where the driver opens it apart."""

        add_stream = self._block._ctx.commands.add_stream
        video, sound = self._block.driver_class.streams_to_open(stream)

        url = add_stream(video)

        if sound is None:
            self._proxied_urls = (url,) if isinstance(url, str) else ()
            self._sound_url = None

            return url, None

        name, audio = sound
        try:
            audio_url = add_stream(audio)
        except Exception:
            self._block._ctx.commands.release_stream(url)
            raise

        self._proxied_urls = (url, audio_url)
        self._sound_url = audio_url

        return url, StreamAudio(uri=audio_url, title=name, language=audio.language)

    @property
    def _adapt_delay_ms(self) -> int:
        """How long a pane has to keep its new size before the stream follows.

        Dragging a window edge resizes every pane dozens of times on the way,
        and every switch costs a reload, so the size has to settle down first.
        """

        return max(self._block.video_params.quality_adapt_delay_sec, 1) * 1000

    @property
    def pane_height_px(self) -> int:
        """How tall this pane is in the pixels a screen actually has.

        The widget measures itself in the logical pixels Qt scales, so on a
        200% display a pane reports half the detail it can really show.
        """

        return int(self._block.height() * self._block.devicePixelRatioF())

    def schedule_adapt(self):
        if self._block.video_params is None or not self._block.streams:
            return

        if self._block.video_params.stream_quality != STREAM_QUALITY_AUTO:
            return

        self._adapt_timer.start(self._adapt_delay_ms)

    def _adapt(self):
        """Fit the stream to the size the pane has settled on."""

        if (
            self._block.is_closing
            or self._block.video_params is None
            or not self._block.streams
        ):
            return

        if self._block.video_params.stream_quality != STREAM_QUALITY_AUTO:
            return

        if self._block.is_error:
            # a video that is already failing has the retry timer looking
            # after it, and reloading underneath that would only confuse it
            return

        if self._block._is_state_change_in_progress:
            self._adapt_timer.start(self._adapt_delay_ms)
            return

        quality, _ = performance.fit(
            self.ladder,
            self.performance_profile,
            self.pane_height_px,
            self.auto_height_limit,
        )

        if quality == self._quality_playing:
            return
        if self._alternate_quality:
            if self.ladder.height_of(quality) == self.ladder.height_of(
                self._alternate_quality
            ):
                return
            self._alternate_quality = None

        self._block._log.debug(
            f"Pane now fits {quality}, switching from {self._quality_playing}"
        )

        self._block.reset(is_link_kept=True)

        self.load_quality(STREAM_QUALITY_AUTO)

    def _with_audio_language(self, stream):
        """Hand the proxy only the audio tracks in the language being played.

        VLC is served a playlist with one audio rendition in it, so which
        of them it is has to be settled here; the proxy is left to pick
        the best of whatever it is given.
        """

        if not stream.audio_tracks:
            return stream

        language = self._language_among(stream.audio_tracks)

        if language is None:
            return stream

        return dataclasses.replace(
            stream, audio_tracks=stream.audio_tracks.for_language(language)
        )

    def _with_origin(self, stream, quality: str):
        """Tell the proxy where this stream came from.

        Services sign the URLs they hand out and stop honouring them after a
        while, so the proxy has to be able to ask for them again rather than
        serve a video that dies partway through.
        """

        origin = StreamOrigin(
            url=str(self._block.video_params.uri),
            quality=quality,
            generation=self.lookup_number if self._block.youtube_id else 0,
            resolver=self.forced,
            browser_feed=self.selected_feed
            or (self.browser_feed if len(self.browser_feeds) > 1 else ""),
            headers=HashableDict(self._block._item_headers) or None,
        )

        return dataclasses.replace(stream, origin=origin)
