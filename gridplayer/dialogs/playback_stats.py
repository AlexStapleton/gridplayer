"""Live readings for one tile. Only poll while its window is open."""

import json
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QLabel,
    QMessageBox,
    QPushButton,
)

from gridplayer.utils.qt import translate


def safe_fields(values):
    """Only app-defined tokens and numeric counters may leave the dialog."""
    from gridplayer.utils.stream_proxy.segment import KNOWN_TYPES

    codecs = {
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
    tokens = {
        "selected_codec": codecs,
        "refused_codec": codecs,
        "renewal_result": {"Refreshed formats", "Original formats"},
        "player": {"MPV", "VLC"},
        "decoder": {
            "no",
            "d3d11va",
            "d3d11va-copy",
            "dxva2",
            "dxva2-copy",
            "nvdec",
            "nvdec-copy",
            "cuda",
            "vaapi",
            "vaapi-copy",
            "vdpau",
            "videotoolbox",
        },
        "transport": {
            "hls",
            "hls_proxy",
            "http",
            "http_hls",
            "direct",
            "dash",
            "dash_live",
        },
        "response": KNOWN_TYPES | {"Other"},
        "format": {
            "MP4",
            "fMP4",
            "MPEG-TS",
            "ADTS",
            "ID3",
            "Unknown",
            "GIF",
            "PNG",
            "JPEG",
            "HTML",
            "Playlist",
        },
        "retry_reason": {
            "Resolution failed",
            "Playback failed",
            "Network failure",
            "Playback stalled",
        },
        "reason": {
            "Incompatible segment",
            "Resolution failed",
            "Playback failed",
            "Retrying",
            "Opened",
        },
        "refused_track": {"audio", "video"},
        "fallback": {
            "Same resolution after HTTP 403",
            "Lower quality after HTTP 403",
            "Feed failed",
            "Incompatible segment",
            "Playwright unavailable",
            "Discovery timed out",
            "Page access denied",
            "Page HTTP error",
            "No media in frames",
            "Browser launch failed",
            "Browser closed",
            "Browser failed",
            "No compatible feed",
            "No media found",
            "Resolver failed",
            "No matching plugin",
        },
        "rule": {"Default", "One time"},
    }
    result = {
        key: values[key]
        for key, allowed in tokens.items()
        if isinstance(values.get(key), str) and values[key] in allowed
    }
    for key in ("selected_format", "refused_format"):
        value = values.get(key)
        if (
            isinstance(value, str)
            and value.isascii()
            and value.isdecimal()
            and len(value) <= 5
        ):
            result[key] = value
    for key in (
        "lookup_number",
        "rule",
        "candidates",
        "refused_status",
        "refused_height",
        "selected_height",
        "first_frame_ms",
        "stalls",
        "size",
        "elapsed",
        "audio",
        "fps",
        "drops",
        "cache",
        "height",
        "limit",
        "retries",
        "waiting",
        "width",
        "video_height",
    ):
        if type(values.get(key)) in (int, float, bool):
            result[key] = values[key]
    result["attempts"] = [
        name
        for name in values.get("attempts", ())
        if name in ("Streamlink", "Direct", "yt-dlp", "Playwright")
    ]
    return result


def safe_report(values):
    return json.dumps(safe_fields(values), indent=2, sort_keys=True)


class PlaybackDialog(QDialog):
    def __init__(self, block):
        super().__init__(block)
        self.setWindowTitle(translate("Playback", "Playback statistics"))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.block = block
        self.fields = {}
        layout = QGridLayout(self)
        form = QFormLayout()
        layout.addLayout(form, 0, 0)
        for key, title in (
            ("rule", translate("Playback", "Resolver rule (row)")),
            ("attempts", translate("Playback", "Resolvers tried")),
            ("fallback", translate("Playback", "First fallback reason")),
            ("reason", translate("Playback", "Result")),
            ("candidates", translate("Playback", "Browser feeds")),
            ("transport", translate("Playback", "Transport")),
            ("response", translate("Playback", "Response type")),
            ("format", translate("Playback", "Detected format")),
            ("size", translate("Playback", "Response bytes")),
            ("elapsed", translate("Playback", "First read (ms)")),
            ("first_frame_ms", translate("Playback", "First frame (ms)")),
            ("stalls", translate("Playback", "Buffering events")),
            ("audio", translate("Playback", "Audio tracks")),
            ("player", translate("Playback", "Player")),
            ("decoder", translate("Playback", "Hardware decoder")),
            ("video", translate("Playback", "Video size")),
            ("fps", translate("Playback", "Source FPS")),
            ("drops", translate("Playback", "Dropped frames")),
            ("cache", translate("Playback", "Buffered seconds")),
            ("waiting", translate("Playback", "Waiting for playback")),
            ("stream", translate("Playback", "Stream")),
            ("height", translate("Playback", "Tile height")),
            ("limit", translate("Playback", "Auto height limit")),
            ("retry_reason", translate("Playback", "Last retry reason")),
            ("retries", translate("Playback", "Retries")),
        ):
            if key == "player":
                form = QFormLayout()
                layout.addLayout(form, 0, 1)
            value = QLabel()
            value.setTextFormat(Qt.TextFormat.PlainText)
            value.setMinimumWidth(170)
            form.addRow(title, value)
            self.fields[key] = value
        copy_button = QPushButton(translate("Playback", "Copy report"))
        copy_button.clicked.connect(
            lambda: QApplication.clipboard().setText(self.report)
        )
        save = QPushButton(translate("Playback", "Save report"))
        save.clicked.connect(self.save_report)
        layout.addWidget(copy_button, 1, 0)
        layout.addWidget(save, 1, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)
        self.refresh()

    def save_report(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            translate("Playback", "Save report"),
            "gridplayer-report.json",
            "JSON (*.json)",
        )
        if path:
            try:
                Path(path).write_text(self.report, encoding="utf-8")
            except OSError:
                QMessageBox.warning(
                    self,
                    self.windowTitle(),
                    translate("Playback", "Could not save report."),
                )

    def refresh(self):
        block = self.block
        if block.is_closing:
            self.close()
            return
        stream = block.stream
        sample = stream.segment_sample()
        reason = None
        if sample and sample.incompatible:
            reason = "Incompatible segment"
        elif block.is_error:
            reason = "Playback failed" if stream.transport else "Resolution failed"
        elif block.recovery.retries:
            reason = "Retrying"
        elif block.is_video_initialized:
            reason = "Opened"
        values = {
            "first_frame_ms": stream.first_frame_ms,
            "stalls": block.buffering.stalls,
            "refused_status": 403 if stream.refused_track else None,
            "refused_track": stream.refused_track,
            "refused_height": stream.refused_height,
            "selected_height": block.streams.height_of(stream.quality_playing)
            if stream.transport
            else None,
            "fallback": stream.fallback,
            "attempts": stream.attempts,
            "reason": reason,
            "retry_reason": block.recovery.retry_reason,
            "rule": "One time" if stream.forced else stream.rule_number or "Default",
            "transport": stream.transport,
            "candidates": len(stream.browser_feeds) if stream.browser_source else None,
            "retries": block.recovery.retries,
        }
        if block.youtube_id and stream.transport:
            values.update(
                lookup_number=stream.lookup_number,
                refused_codec=stream.refused_codec,
                refused_format=stream.refused_format,
                renewal_result=stream.renewal_result,
            )
            if stream.quality_playing in block.streams:
                selected = block.streams[stream.quality_playing]
                values.update(
                    selected_codec=selected.video_codec,
                    selected_format=selected.format_id,
                )
        if sample:
            values.update(
                response=sample.content_type,
                format=sample.media_format,
                size=sample.size,
                elapsed=sample.elapsed_ms,
            )
        if block.is_video_initialized:
            frame = block.video_driver
            stats = frame.video_driver.playback_stats()
            track = frame.media.cur_video_track
            if track:
                values["width"], values["video_height"] = track.video_dimensions
            values = {
                **values,
                "audio": len(frame.audio_tracks or ()),
                "player": frame.media_lib.name if frame.media_lib else None,
                "decoder": stats.decoder,
                "video": " x ".join(map(str, track.video_dimensions))
                if track
                else None,
                "fps": round(track.fps, 2) if track and track.fps else None,
                "drops": stats.dropped,
                "cache": round(stats.cache_seconds, 1)
                if stats.cache_seconds is not None
                else None,
                "waiting": block.buffering.is_waiting,
                "stream": block.stream.quality_detail(),
                "height": block.stream.pane_height_px,
                "limit": block.stream.auto_height_limit
                or translate("Playback", "No limit"),
                "retries": block.recovery.retries,
            }
        self.report = safe_report(values)
        values["attempts"] = " → ".join(stream.attempts)
        if "waiting" in values:
            values["waiting"] = (
                translate("Playback", "Yes")
                if values["waiting"]
                else translate("Playback", "No")
            )

        labels = {
            "Playwright unavailable": translate("Playback", "Playwright unavailable"),
            "Discovery timed out": translate("Playback", "Discovery timed out"),
            "Same resolution after HTTP 403": translate(
                "Playback", "Same resolution after HTTP 403"
            ),
            "Lower quality after HTTP 403": translate(
                "Playback", "Lower quality after HTTP 403"
            ),
            "Feed failed": translate("Playback", "Feed failed"),
            "Page access denied": translate("Playback", "Page access denied"),
            "Page HTTP error": translate("Playback", "Page HTTP error"),
            "No media in frames": translate("Playback", "No media in frames"),
            "Browser launch failed": translate("Playback", "Browser launch failed"),
            "Browser closed": translate("Playback", "Browser closed"),
            "Browser failed": translate("Playback", "Browser failed"),
            "No compatible feed": translate("Playback", "No compatible feed"),
            "No media found": translate("Playback", "No media found"),
            "Resolver failed": translate("Playback", "Resolver failed"),
            "No matching plugin": translate("Playback", "No matching plugin"),
            "Incompatible segment": translate("Playback", "Incompatible segment"),
            "Resolution failed": translate("Playback", "Resolution failed"),
            "Playback failed": translate("Playback", "Playback failed"),
            "Retrying": translate("Playback", "Retrying"),
            "Opened": translate("Playback", "Opened"),
            "Default": translate("Playback", "Default"),
            "One time": translate("Playback", "One time"),
            "Unknown": translate("Playback", "Unknown"),
            "Other": translate("Playback", "Other"),
            "Network failure": translate("Playback", "Network failure"),
            "Playback stalled": translate("Playback", "Playback stalled"),
        }
        for key in ("fallback", "reason", "retry_reason", "rule", "format", "response"):
            values[key] = labels.get(values.get(key), values.get(key))
        for key, label in self.fields.items():
            value = values.get(key)
            label.setText(
                str(value)
                if value is not None and value != ""
                else translate("Playback", "Unavailable")
            )
