"""Public properties of discovered media. Do not keep manifest URLs or headers."""

import re
from dataclasses import dataclass, replace
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

MAX_MANIFEST_BYTES = 512 * 1024


@dataclass(frozen=True)
class FeedInfo:
    live: bool | None = None
    preview: bool = False
    heights: tuple[int, ...] = ()
    audio: tuple[str, ...] = ()
    audio_count: int | None = None

    def priority(self):
        # A short clip or an explicitly named preview can still be chosen manually.
        return self.preview, self.live is not True, not bool(self.heights)


def _height(value):
    return int(value) if re.fullmatch(r"[1-9][0-9]{0,4}", value) else None


def _tracks(languages):
    # Never display free-form names, which can contain page identifiers.
    return tuple(
        sorted(
            {
                lang.lower()
                for lang in languages
                if re.fullmatch(r"[a-zA-Z]{2,3}(?:-[a-zA-Z]{2})?", lang)
            }
        )
    )


def _hls(text):
    heights = set()
    audio = []
    duration = 0.0
    segments = False
    for line in text.splitlines():
        if line.startswith("#EXT-X-STREAM-INF:"):
            match = re.search(r"RESOLUTION=\d+x(\d{1,5})\b", line)
            if match:
                heights.add(int(match[1]))
        elif line.startswith("#EXT-X-MEDIA:") and "TYPE=AUDIO" in line:
            lang = re.search(r'LANGUAGE="([^"]*)"', line)
            audio.append(lang[1] if lang else "")
        elif line.startswith("#EXTINF:"):
            segments = True
            try:
                duration += float(line[8:].partition(",")[0])
            except ValueError:
                pass
    live = (
        ("#EXT-X-ENDLIST" not in text and "#EXT-X-PLAYLIST-TYPE:VOD" not in text)
        if segments
        else None
    )
    return FeedInfo(
        live,
        live is False and 0 < duration <= 30,
        tuple(sorted(heights)),
        _tracks(audio),
        len(audio) or None,
    )


def _dash(text):
    if "<!DOCTYPE" in text.upper():
        return FeedInfo()
    root = ET.fromstring(text)
    if root.tag.split("}")[-1] != "MPD":
        return FeedInfo()
    heights = set()
    audio = []
    for group in root.findall(".//{*}AdaptationSet"):
        audio_group = group.get("contentType") == "audio" or group.get(
            "mimeType", ""
        ).startswith("audio/")
        for rep in group.findall("{*}Representation"):
            audio_group |= rep.get("mimeType", "").startswith("audio/")
            h = _height(rep.get("height", group.get("height", "")))
            if h:
                heights.add(h)
        if audio_group:
            audio.append(group.get("lang", ""))
    live = root.get("type") == "dynamic"
    duration = re.fullmatch(r"PT([0-9.]+)S", root.get("mediaPresentationDuration", ""))
    return FeedInfo(
        live,
        not live and bool(duration and 0 < float(duration[1]) <= 30),
        tuple(sorted(heights)),
        _tracks(audio),
        len(audio) or None,
    )


def feed_info(url, kind, body=b""):
    info = FeedInfo()
    if body and len(body) <= MAX_MANIFEST_BYTES:
        try:
            text = body.decode("utf-8-sig").strip()
            if kind == "hls" and text.startswith("#EXTM3U"):
                info = _hls(text)
            elif kind == "dash":
                info = _dash(text)
        except (ValueError, ET.ParseError):
            pass
    if info.live is not True and re.search(
        r"(?:^|[/_.-])(?:preview|trailer|teaser)(?:[/_.-]|$)", urlsplit(url).path, re.I
    ):
        return replace(info, preview=True)
    return info
