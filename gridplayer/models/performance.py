"""Local Auto stream policy. Explicit renditions bypass this module."""

import ctypes
import sys
from functools import cache

from gridplayer.params.static import MpvPictureQuality


@cache
def adapters():
    """Active Windows displays, without device IDs or a shell process."""
    if sys.platform != "win32":
        return ()

    class Display(ctypes.Structure):
        _fields_ = [
            ("size", ctypes.c_uint32),
            ("name", ctypes.c_wchar * 32),
            ("description", ctypes.c_wchar * 128),
            ("flags", ctypes.c_uint32),
            ("device_id", ctypes.c_wchar * 128),
            ("key", ctypes.c_wchar * 128),
        ]

    display = Display()
    names = []
    for index in range(64):
        display.size = ctypes.sizeof(display)
        if not ctypes.windll.user32.EnumDisplayDevicesW(
            None, index, ctypes.byref(display), 0
        ):
            break
        if display.flags & 1 and display.description not in names:
            names.append(display.description)
    return tuple(names)


def hardware():
    names = " ".join(adapters()).lower()
    if "rtx 5070 ti" in names:
        return "RTX 5070 Ti"
    if "uhd" in names and "620" in names:
        return "UHD 620"
    return "Other"


def effective(profile):
    if profile == "automatic":
        return {"UHD 620": "balanced", "RTX 5070 Ti": "quality"}.get(
            hardware(), "custom"
        )
    return profile


def picture_quality(profile, setting):
    if setting == MpvPictureQuality.AUTO and effective(profile) == "efficiency":
        return MpvPictureQuality.FAST
    return setting


def height_limit(profile, fixed, pressure):
    ceiling = {"efficiency": 720, "balanced": 1080}.get(effective(profile), 0)
    return min((h for h in (ceiling, fixed, pressure) if h > 0), default=0)


def target_height(profile, height):
    # Do not magnify a 4K pane further. The user's hard ceiling still wins.
    if effective(profile) == "quality":
        return max(height, min(2160, height * 3 // 2))
    return height


def fit(ladder, profile, height, limit):
    target = target_height(profile, height)
    selected = ladder.fit_to_height(target, limit)
    if (
        profile == "custom"
        or selected[1].video_codec not in {"av01", "av1"}
        or hardware() != "UHD 620"
    ):
        return selected

    # Avoid AV1 only when yt-dlp offers a known hardware-friendly codec
    # without increasing the decoding load by jumping to a higher rung.
    from gridplayer.models.stream import Streams

    ceiling = ladder.height_of(selected[0])
    compatible = {
        key: stream
        for key, stream in ladder.video_streams.items()
        if stream.video_codec in {"avc1", "h264", "vp09", "vp9", "hev1", "hvc1", "hevc"}
        and (size := ladder.height_of(key))
        and ceiling
        and size <= ceiling
        and (not limit or size <= limit)
    }
    if not compatible:
        return selected
    return Streams(compatible).fit_to_height(target, limit)
