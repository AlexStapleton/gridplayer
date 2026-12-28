import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from functools import lru_cache
from typing import Optional

from gridplayer.params.static import URLResolver
from gridplayer.utils.track_language import parse_preferences, pick_by_language


class HashableDict(dict):
    def __hash__(self):
        return hash(frozenset(self.items()))


@dataclass(frozen=True, order=True)
class StreamCookie:
    """A cookie a site set as its link was resolved. Its value is left out of
    what is printed, and so of the log."""

    name: str
    value: str = field(repr=False)
    domain: str
    path: str = "/"
    is_secure: bool = False


@dataclass(frozen=True)
class StreamSessionOpts:
    service: str
    session_headers: HashableDict | None
    cookies: tuple[StreamCookie, ...] = ()


# what the proxy answers with a playlist instead of the media itself, which
# VLC opens with its "adaptive" demuxer
ADAPTIVE_PROTOCOLS = frozenset({"hls", "hls_proxy", "dash", "http_hls"})

# standing instructions: what to pick, rather than which rung was picked.
# A ladder is rebuilt whenever a pane reloads, and the rungs are named by
# whatever the service called its formats that day, so a choice kept as a
# rung name is a choice that quietly stops meaning the same thing. These
# are kept as they were asked for and answered again each time.
STREAM_QUALITY_AUTO = "auto"
STREAM_QUALITY_BEST = "best"
STREAM_QUALITY_AUDIO_ONLY = "best_audio_only"

STANDING_QUALITIES = frozenset(
    {STREAM_QUALITY_AUTO, STREAM_QUALITY_BEST, STREAM_QUALITY_AUDIO_ONLY}
)


@dataclass(frozen=True)
class StreamOrigin:
    """Where a stream came from, so that it can be resolved again.

    Services hand out signed URLs that stop working after a while, and there
    is nothing in such a URL to repair once it has: the page it was resolved
    from has to be resolved anew to get another one.
    """

    url: str
    quality: str
    audio_track: str | None = None
    # what the page itself was fetched with, a channel list's user agent
    # and referrer, to fetch it again with
    headers: HashableDict | None = None
    browser_feed: str = ""
    resolver: URLResolver | None = None
    # Share renewal across the tracks of one YouTube lookup only.
    generation: int = 0


@dataclass(frozen=True)
class StreamFragment:
    """A single segment of a fragmented stream (DASH segment, byte range, ...)."""

    url: str
    duration: float = 0.0
    byterange: str | None = None


@dataclass(frozen=True)
class Stream:
    url: str
    protocol: str
    is_audio_only: bool = False
    video_codec: str | None = None
    # what the source calls the language of this stream's audio, in whatever
    # spelling it uses; see gridplayer.utils.track_language
    language: str | None = None
    # the language the video was made in, as opposed to dubbed into, which
    # is the one to fall back on when the viewer asked for none of them
    is_original_language: bool = False
    session: StreamSessionOpts | None = None
    audio_tracks: Optional["Streams"] = None
    fragments: tuple[StreamFragment, ...] | None = None
    init_fragment: StreamFragment | None = None
    duration: float = 0.0
    origin: StreamOrigin | None = None
    # How much the host gives at full speed in one request, the rest of a file
    # asked for to its end being slowed to about its bit rate (yt-dlp's
    # http_chunk_size, on YouTube's): the proxy asks for it in pieces this
    # size. None where it's asked for as it is.
    piece_size: int | None = None
    # A live DASH manifest, to be followed: VLC does, mpv can't. For mpv the proxy
    # serves it as live HLS ("dash_live"), the video at most max_height tall, and
    # the picture and the sound in each language as playlists of their own:
    # rendition "video", "audio:en", see stream_proxy.dash_live.
    is_live_dash: bool = False
    max_height: int = 0
    rendition: str | None = None
    # and its sound by the languages asked for, as they're typed in the settings
    languages_asked: str = ""
    format_id: str | None = None

    @property
    def is_adaptive(self) -> bool:
        """VLC opens this with its adaptive demuxer rather than a plain one.

        That demuxer restarts the video decoder on every seek, where a plain
        one just seeks. A manifest handed over untouched is demuxed adaptively
        too, but only a live one ever is, and a live stream cannot be seeked.
        """

        return bool(self.audio_tracks) or self.protocol in ADAPTIVE_PROTOCOLS

    @property
    def is_complex(self) -> bool:
        """Stream carries data that does not fit into a proxy URL query."""

        return bool(
            self.audio_tracks
            or self.fragments
            or self.duration
            or self.piece_size
            or self.max_height
            or self.languages_asked
            or self.rendition is not None
        )

    @property
    def is_refreshable(self) -> bool:
        """Stream knows where it came from, so its URLs can be renewed."""

        return self.origin is not None

    @property
    def has_fragmented_file(self) -> bool:
        """The picture or the sound that will be played of this is a file in fragments."""

        return self.protocol == "http_hls" or (
            bool(self.audio_tracks) and self.audio_tracks.best[1].protocol == "http_hls"
        )

    def as_file(self) -> "Stream":
        """A file in fragments, for what can open one as it is and has no need of the
        playlist made of it for VLC."""

        return replace(self, protocol="http") if self.protocol == "http_hls" else self

    def apart(self) -> tuple["Stream", str, "Stream"]:
        """The picture with no sound, the best of its sound and that one's name,
        for a stream with separate audio tracks.

        Noted on the sound is which it is, so that it can be found again once
        renewed.
        """

        name, audio_track = self.audio_tracks.best

        if self.origin is not None:
            audio_track = replace(
                audio_track, origin=replace(self.origin, audio_track=name)
            )

        return replace(self, audio_tracks=None), name, audio_track


class Streams:
    def __init__(self, streams: dict[str, Stream] | None = None):
        if streams:
            self.streams = HashableDict(streams)
        else:
            self.streams = HashableDict()

    def __hash__(self):
        return hash(self.streams)

    def __getitem__(self, key):
        return self.streams[key]

    def __setitem__(self, key, value):
        self.streams[key] = value

    def __len__(self):
        return len(self.streams)

    def __iter__(self):
        return iter(self.streams)

    def __contains__(self, key):
        return key in self.streams

    def __reversed__(self):
        return reversed(self.streams)

    def items(self) -> Iterable[tuple[str, Stream]]:
        return self.streams.items()

    @property
    def video_streams(self) -> dict[str, Stream]:
        return {k: v for k, v in self.streams.items() if not v.is_audio_only}

    @property
    def audio_only_streams(self) -> dict[str, Stream]:
        return {k: v for k, v in self.streams.items() if v.is_audio_only}

    def _end(self, *, best: bool, audio_only: bool = False):
        # Resolver order defines Best and Worst. Keep the first audio
        # option as a fallback for lists without video.
        items = self.streams.items()
        fallback = None
        for name, stream in reversed(items) if best else items:
            if stream.is_audio_only == audio_only:
                return name, stream
            if not audio_only and fallback is None:
                fallback = name, stream
        return fallback

    @property
    def best_audio_only(self) -> tuple[str, Stream] | None:
        return self._end(best=True, audio_only=True)

    @property
    def worst_audio_only(self) -> tuple[str, Stream] | None:
        return self._end(best=False, audio_only=True)

    @property
    def best(self) -> tuple[str, Stream]:
        return self._end(best=True)

    @property
    def worst(self) -> tuple[str, Stream]:
        return self._end(best=False)

    @property
    def languages(self) -> tuple[str, ...]:
        """The distinct languages these streams are offered in.

        A rung that names no language is not a language of its own: plenty
        of ladders tag nothing at all, and that makes them monolingual
        rather than a ladder in the unnamed language.
        """

        languages = (
            stream.language for stream in self.streams.values() if stream.language
        )

        return tuple(dict.fromkeys(languages))

    @property
    def is_multilingual(self) -> bool:
        """There is a language here worth choosing between."""

        return len(self.languages) > 1

    @property
    def original_language(self) -> str | None:
        """The language the video was made in, where the source says."""

        return next(
            (
                stream.language
                for stream in self.streams.values()
                if stream.is_original_language and stream.language
            ),
            None,
        )

    def language_for(self, preferences: str) -> str | None:
        """Which of these languages to play, given the ones asked for.

        Nothing to choose between is not a choice, so a ladder offered in
        a single language answers with none at all.
        """

        if not self.is_multilingual:
            return None

        languages = self.languages

        preferred = pick_by_language(
            parse_preferences(preferences),
            [(language, language) for language in languages],
        )

        # falling back on the language the video was made in, rather than
        # on whichever dub the site happened to list first
        return preferred or self.original_language or languages[0]

    def for_language(self, language: str | None) -> "Streams":
        """The rungs carrying one language, out of a ladder that mixes several.

        Sites that dub a video hand back the whole ladder once per language,
        so picking a size means picking a language too unless the ones
        nobody asked for are set aside first.
        """

        if not language:
            return self

        matching = {
            name: stream
            for name, stream in self.streams.items()
            if stream.language == language or _is_language_neutral(stream)
        }

        # a language that answers for nothing here is no reason to offer
        # an empty ladder
        return Streams(matching) if matching else self

    @property
    def heights(self) -> set[int]:
        return {h for key in self.video_streams if (h := _quality_height(key))}

    @staticmethod
    def height_of(quality: str | None) -> int | None:
        return _quality_height(quality) if quality else None

    def fit_to_height(self, height: int, max_height: int = 0) -> tuple[str, Stream]:
        """Pick the cheapest rung that still fills a box this tall.

        Anything below the box would be upscaled into a blurrier picture than
        the pane can show, so the smallest one that is not is the best deal.
        """

        # Resolvers can group formats by codec. A higher resolution may
        # appear before a cheaper one that fills the pane just as well.
        fit = smaller = oversized = None
        for quality, stream in self.items():
            if stream.is_audio_only:
                continue
            size = _quality_height(quality)
            if size is None:
                continue
            if max_height > 0 and size > max_height:
                if oversized is None or size < oversized[0]:
                    oversized = size, quality, stream
            elif size == height:
                return quality, stream
            elif size > height:
                if fit is None or size < fit[0]:
                    fit = size, quality, stream
            elif smaller is None or size >= smaller[0]:
                smaller = size, quality, stream

        choice = fit or smaller or oversized
        return choice[1:] if choice else self.best

    def by_quality(self, quality: str) -> tuple[str, Stream]:
        # the worst ones are no longer offered anywhere, but they are still
        # in playlists and settings files that were written while they
        # were, and reading one of those as "best" would answer someone
        # who asked for the cheapest rung with the dearest one
        if quality == "best":
            return self.best
        if quality == "worst":
            return self.worst
        if quality == "best_audio_only" and (audio := self.best_audio_only):
            return audio
        if quality == "worst_audio_only" and (audio := self.worst_audio_only):
            return audio

        if self.streams.get(quality):
            return quality, self.streams[quality]

        return self._guess_quality(quality)

    def _guess_quality(self, quality: str) -> tuple[str, Stream]:
        quality_lines = _quality_height(quality)
        if quality_lines is None:
            return self.best

        for quality_code, stream_url in reversed(self.video_streams.items()):
            stream_lines = _quality_height(quality_code)
            if stream_lines is None:
                continue

            if stream_lines <= quality_lines:
                return quality_code, stream_url

        return self.best


def _is_language_neutral(stream: Stream) -> bool:
    """A rung that belongs to no language and stands in the way of none.

    A silent rung takes its language from whichever audio track is paired
    with it, so every language has the same claim on it. A rung that
    carries its own untagged sound is a different matter: it is in some
    language nobody can name, so it only gets in the way of the ones
    that can be.
    """

    return stream.language is None and bool(stream.audio_tracks)


@lru_cache(maxsize=512)
def _quality_height(quality: str) -> int | None:
    """How tall a stream a quality code promises, where it says so at all.

    Codes are whatever the service called the format, so "1080p60 [vp9]" is
    as good as it gets and "Unknown 2" has nothing to go on. A number with
    no "p" after it is something else: "9300k" is a bitrate, not a stream
    9300 lines tall.
    """

    height = re.match(r"^(\d+)p", quality)

    return int(height.group(1)) if height else None


def short_quality_name(quality: str) -> str:
    """The size a quality code starts with, without the codec and the rest.

    "1080p60 [vp9] (video only)" says "1080p60" in a word, and the menu is
    there for the rest. A code that names no size is left as it is.
    """

    size = re.match(r"^\d+p\d*(?=\s|$)", quality)

    return size.group(0) if size else quality
