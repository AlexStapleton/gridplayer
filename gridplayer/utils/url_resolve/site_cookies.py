"""The cookies a site set while its link was resolved, for its stream to be
fetched with: a host can turn away whoever comes without them.

Only those the user has not stored: the ones stored go on every session as it is,
and off it again once they are deleted. Kept with the stream, in memory, each sent
only where its site said. Never logged.
"""

from collections.abc import Iterable
from functools import lru_cache
from http.cookiejar import Cookie

from gridplayer.models.stream import StreamCookie
from gridplayer.utils.cookies import cookie_jar, cookies_stamp
from gridplayer.utils.percent_re import untangle_percent_re


def cookies_of_session(session) -> tuple[StreamCookie, ...]:
    """What a Streamlink session has come by."""

    return _not_stored(
        _of_cookie(cookie)
        for cookie in session.http.cookies
        if cookie.domain and not cookie.is_expired()
    )


def cookies_of_format(fmt: dict) -> tuple[StreamCookie, ...]:
    """What yt-dlp gives with a format, as the site's own Set-Cookie headers."""

    return _not_stored(format_cookies(fmt)) if fmt.get("cookies") else ()


def format_cookies(fmt: dict) -> tuple[StreamCookie, ...]:
    """Parse the format independently of saved settings for a checkup."""
    said = fmt.get("cookies")

    if not said:
        return ()

    from yt_dlp.cookies import LenientSimpleCookie

    # yt-dlp patches urllib3 as it is imported
    untangle_percent_re()

    return tuple(
        StreamCookie(
            name=name,
            value=morsel.value,
            domain=morsel["domain"],
            path=morsel["path"] or "/",
            is_secure=bool(morsel["secure"]),
        )
        for name, morsel in LenientSimpleCookie(said).items()
        # one with no site to it would go to every host
        if morsel["domain"]
    )


def put_cookies(session, cookies: Iterable[StreamCookie]) -> None:
    for cookie in cookies:
        session.http.cookies.set(
            cookie.name,
            cookie.value,
            domain=cookie.domain,
            path=cookie.path,
            secure=cookie.is_secure,
        )


def _of_cookie(cookie: Cookie) -> StreamCookie:
    return StreamCookie(
        name=cookie.name,
        value=cookie.value or "",
        domain=cookie.domain,
        path=cookie.path,
        is_secure=cookie.secure,
    )


def _not_stored(cookies: Iterable[StreamCookie]) -> tuple[StreamCookie, ...]:
    stored = _stored(cookies_stamp())

    return tuple(sorted({cookie for cookie in cookies if cookie not in stored}))


@lru_cache(maxsize=1)
def _stored(_stamp) -> frozenset[StreamCookie]:
    """Asked for each format of a video: gone through once for as long as the
    store stays as it is, which its stamp says."""

    return frozenset(_of_cookie(cookie) for cookie in cookie_jar() or ())
