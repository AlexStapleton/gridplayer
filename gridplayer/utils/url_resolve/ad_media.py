"""Exclude explicitly identified ad media from playback candidates."""

from urllib.parse import parse_qs, urlsplit


def is_ad_media(url: str) -> bool:
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".")
    except ValueError:
        return False
    # Match host boundaries. Titles, signed tokens and ordinary paths may
    # contain "ad" even when the stream is the requested content.
    domain = "." + host
    if domain.endswith(
        (".doubleclick.net", ".googlesyndication.com", ".googleadservices.com")
    ):
        return True
    if not domain.endswith(".googlevideo.com"):
        return False
    return (
        "yt_ads" in parse_qs(parts.query).get("source", ())
        or "/source/yt_ads/" in parts.path
    )
