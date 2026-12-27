"""Inspect the relay's existing first read. Never store the bytes or raw headers."""

from dataclasses import dataclass

KNOWN_TYPES = frozenset(
    {
        "image/gif",
        "image/png",
        "image/jpeg",
        "text/html",
        "video/mp2t",
        "video/mp4",
        "audio/mp4",
        "application/octet-stream",
        "video/unknown",
        "audio/aac",
        "application/vnd.apple.mpegurl",
        "application/x-mpegurl",
        "video/iso.segment",
    }
)


@dataclass(frozen=True)
class SegmentInfo:
    content_type: str
    media_format: str
    size: int | None
    elapsed_ms: int

    @property
    def incompatible(self):
        return self.media_format in {"GIF", "PNG", "JPEG", "HTML", "Playlist"}


def detect_format(data: bytes) -> str:
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "GIF"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if data.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    start = data.removeprefix(b"\xef\xbb\xbf").lstrip()
    if (
        start[:24]
        .lower()
        .startswith((b"<!doctype html", b"<html", b"<head>", b"<body>"))
    ):
        return "HTML"
    if start.startswith(b"#EXTM3U"):
        return "Playlist"
    if len(data) > 376 and data[0] == data[188] == data[376] == 0x47:
        return "MPEG-TS"
    if len(data) >= 8 and int.from_bytes(data[:4], "big") >= 8:
        if data[4:8] in (b"ftyp", b"moov"):
            return "MP4"
        if data[4:8] in (b"styp", b"moof", b"sidx"):
            return "fMP4"
    if data.startswith(b"ID3"):
        return "ID3"
    if len(data) >= 7 and data[0] == 255 and data[1] & 0xF6 == 0xF0:
        return "ADTS"
    return "Unknown"


def inspect_segment(headers, first, elapsed_ms):
    content_type = headers.get("Content-Type", "").partition(";")[0].strip().lower()
    size = headers.get("Content-Length", "")
    detected = detect_format(first[:512])
    if detected == "MPEG-TS":
        headers["Content-Type"] = "video/mp2t"
    elif detected in {"MP4", "fMP4"} and content_type.startswith(("image/", "text/")):
        headers["Content-Type"] = "application/mp4"
    return SegmentInfo(
        content_type if content_type in KNOWN_TYPES else "Other",
        detected,
        int(size) if size.isdecimal() and len(size) < 20 else None,
        elapsed_ms,
    )
