"""Repeat browser_recovery using Streamlink's live reader and tile retries."""

from tests.real_app.browser_recovery import SETTINGS as PROXY_SETTINGS
from tests.real_app.browser_recovery import scenario as scenario

SETTINGS = {**PROXY_SETTINGS, "streaming/hls_via_streamlink": True}
