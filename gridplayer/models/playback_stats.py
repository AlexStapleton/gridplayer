"""Counters read from a player and the optional Auto quality backoff."""

from dataclasses import dataclass

VIDEO_CODECS = frozenset(
    {
        "av01",
        "av1",
        "vp09",
        "vp9",
        "avc1",
        "h264",
        "hev1",
        "hvc1",
        "hevc",
        "vp8",
    }
)
TRANSPORTS = frozenset(
    {
        "hls",
        "hls_proxy",
        "http",
        "http_hls",
        "direct",
        "dash",
        "dash_live",
    }
)


def safe_format_id(value):
    """Only numeric YouTube itags may enter reports or diagnostic logs."""
    if (
        isinstance(value, str)
        and 0 < len(value) <= 5
        and value.isascii()
        and value.isdecimal()
    ):
        return value
    return None


@dataclass(frozen=True)
class PlaybackStats:
    decoder: str | None = None
    dropped: int | None = None
    cache_seconds: float | None = None

    @classmethod
    def from_mpv(cls, text):
        # expand-text gives an empty field where a property is unavailable.
        if not isinstance(text, str) or text.count("|") != 3:
            return cls()
        decoder, output, decode, cache = text.split("|")
        drops = [int(n) for n in (output, decode) if n.isdecimal()]
        try:
            seconds = float(cache)
        except ValueError:
            seconds = None
        return cls(decoder or None, sum(drops) if drops else None, seconds)


@dataclass
class QualityPressure:
    """Sample every two seconds. Never change more than one height at once."""

    limit: int = 0
    previous: int | None = None
    busy: int = 0
    calm: int = 0
    # If a promotion immediately brings the drops back, spend longer at
    # the lower resolution before paying for another reload.
    promotion_watch: int = 0
    recovery_samples: int = 15

    def reset_samples(self):
        self.previous = None
        self.calm = self.busy = 0

    def update(self, dropped, waiting, heights, playing):
        before = self.previous
        self.previous = dropped
        if dropped is not None and before is not None and dropped < before:
            self.reset_samples()
            return False

        lost = dropped - before if before is not None and dropped is not None else 0
        stressed = waiting or lost >= 4
        self.busy = self.busy + 1 if stressed else 0
        self.calm = self.calm + 1 if not waiting and not lost else 0

        if self.promotion_watch:
            self.promotion_watch -= 1
            if not self.promotion_watch:
                self.recovery_samples = 15

        old = self.limit
        if self.busy >= 3 and playing:
            lower = [height for height in heights if height < playing]
            if lower:
                self.limit = max(lower)
                if self.promotion_watch:
                    self.recovery_samples = min(60, self.recovery_samples * 2)
                    self.promotion_watch = 0
        elif self.limit and self.calm >= self.recovery_samples:
            self.promotion_watch = 15
            higher = [height for height in heights if height > self.limit]
            self.limit = min(higher) if len(higher) > 1 else 0

        if self.limit == old:
            return False
        self.reset_samples()
        return True
