"""Live readings for one tile. Only poll while its window is open."""

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QDialog, QFormLayout, QLabel

from gridplayer.utils.qt import translate


class PlaybackDialog(QDialog):
    def __init__(self, block):
        super().__init__(block)
        self.setWindowTitle(translate("Playback", "Playback statistics"))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.block = block
        self.fields = {}
        form = QFormLayout(self)
        for key, title in (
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
            ("retries", translate("Playback", "Retries")),
        ):
            value = QLabel()
            value.setTextFormat(Qt.TextFormat.PlainText)
            value.setMinimumWidth(170)
            form.addRow(title, value)
            self.fields[key] = value
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)
        self.refresh()

    def refresh(self):
        block = self.block
        if block.is_closing:
            self.close()
            return
        values = {}
        if block.is_video_initialized:
            frame = block.video_driver
            stats = frame.video_driver.playback_stats()
            track = frame.media.cur_video_track
            values = {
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
                "waiting": translate("Playback", "Yes")
                if block.buffering.is_waiting
                else translate("Playback", "No"),
                "stream": block.stream.quality_detail(),
                "height": block.stream.pane_height_px,
                "limit": block.stream.auto_height_limit
                or translate("Playback", "No limit"),
                "retries": block.recovery.retries,
            }
        for key, label in self.fields.items():
            value = values.get(key)
            label.setText(
                str(value)
                if value is not None and value != ""
                else translate("Playback", "Unavailable")
            )
