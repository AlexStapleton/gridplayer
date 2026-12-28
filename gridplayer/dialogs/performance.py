"""Live grid readings and a bounded local playback benchmark."""

import json
from itertools import pairwise
from pathlib import Path
from statistics import mean
from time import monotonic

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from gridplayer.dialogs.playback_stats import safe_fields
from gridplayer.models import performance
from gridplayer.models.video import Video
from gridplayer.params.static import VideoEndAction, VideoInitialState
from gridplayer.settings import Settings
from gridplayer.utils.performance import Monitor
from gridplayer.utils.qt import translate

STAGES = (1, 4, 9, 16)
SECONDS = 15


def summarize(samples):
    result = {}
    for key in ("cpu_percent", "rss_mib", "gpu_videodecode_percent", "gpu_3d_percent"):
        values = [s["resources"][key] for s in samples if key in s["resources"]]
        if values:
            result[key] = round(mean(values), 1)
    for key in ("private_mib", "gpu_dedicated_mib", "gpu_shared_mib", "handles"):
        values = [s["resources"][key] for s in samples if key in s["resources"]]
        if values:
            result[f"peak_{key}"] = max(values)
    for key in ("drops", "stalls"):
        # A counter can reset when the clip loops. Do not turn a missing
        # reading into a report of zero dropped frames.
        totals = []
        for column in zip(*(s["tiles"] for s in samples), strict=True):
            values = [t[key] for t in column if key in t]
            if len(values) < 2:
                break
            totals.append(sum(b - a if b >= a else b for a, b in pairwise(values)))
        else:
            result[key] = sum(totals)
    return result


def tile_state(block):
    if block.recovery.is_reconnecting:
        return "retry"
    if block.is_error:
        error = block.status.last_error
        if error and error.is_network:
            return "network"
        return "error"
    if block.is_stopped:
        return "stopped"
    if not block.is_video_initialized:
        return "opening"
    if block.video_params.is_paused or block.sync.is_held:
        return "paused"
    if block.buffering.is_waiting:
        return "buffering"
    if block.stream.pressure_limit:
        return "reduced"
    return "playing"


def tile_report(block):
    data = {
        "stalls": block.buffering.stalls,
        "first_frame_ms": block.stream.first_frame_ms,
        "height": block.stream.pane_height_px,
    }
    codec = None
    if block.is_video_initialized:
        frame = block.video_driver
        stats = frame.video_driver.playback_stats()
        data.update(
            player=frame.media_lib.name if frame.media_lib else None,
            decoder=stats.decoder,
            drops=stats.dropped,
            waiting=block.buffering.is_waiting,
        )
        track = frame.media.cur_video_track
        if track:
            data["width"], data["video_height"] = track.video_dimensions
            data["fps"] = track.fps
            codec = (track.codec or "").lower()
    report = safe_fields(data)
    report.pop("attempts")
    if codec in {
        "avc1",
        "h264",
        "av01",
        "av1",
        "vp09",
        "vp9",
        "hvc1",
        "hev1",
        "hevc",
        "h265",
        "mpeg2video",
    }:
        report["codec"] = codec
    report["state"] = tile_state(block)
    report["playing"] = report["state"] in {"playing", "reduced"}
    report["retries"] = block.recovery.retries
    report["pressure_limit"] = block.stream.pressure_limit
    return report


class PerformanceDialog(QDialog):
    def __init__(self, parent, context):
        super().__init__(parent)
        self.ctx = context
        self.monitor = Monitor()
        self.setWindowTitle(translate("Performance", "Performance"))
        self.resize(960, 500)
        layout = QVBoxLayout(self)
        self.info = QLabel()
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        columns = (
            translate("Performance", "Tile"),
            translate("Performance", "Status"),
            translate("Performance", "Video"),
            translate("Performance", "Codec"),
            translate("Performance", "Decoder"),
            translate("Performance", "Drops"),
            translate("Performance", "Stalls"),
            translate("Performance", "First frame (ms)"),
        )
        self.states = {
            "retry": translate("Performance", "Retrying"),
            "network": translate("Performance", "Network error"),
            "error": translate("Performance", "Failed"),
            "stopped": translate("Performance", "Stopped"),
            "opening": translate("Performance", "Opening"),
            "paused": translate("Performance", "Paused"),
            "buffering": translate("Performance", "Buffering"),
            "reduced": translate("Performance", "Reduced quality"),
            "playing": translate("Performance", "Playing"),
        }
        self.table = QTableWidget(0, len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        self.table.setColumnWidth(1, 145)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)
        hint = QLabel(
            translate(
                "Performance",
                "A dash means unavailable. CPU, memory and GPU cover GridPlayer and its children. Network receive covers the whole system. To benchmark, start with an empty window and choose a local video.",
            )
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.results = QLabel()
        self.results.setWordWrap(True)
        self.results.setMinimumHeight(
            self.fontMetrics().lineSpacing() * len(STAGES) + 6
        )
        layout.addWidget(self.results)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.run = QPushButton()
        self.run.clicked.connect(self.toggle)
        buttons.addWidget(self.run)
        save = QPushButton(translate("Performance", "Export performance report"))
        save.clicked.connect(self.export)
        buttons.addWidget(save)
        close = QPushButton(translate("Performance", "Close"))
        close.clicked.connect(self.reject)
        buttons.addWidget(close)
        self.ids = set()
        self.profile = Settings().get("streaming/performance_profile")
        self.report = {
            "hardware": performance.hardware(),
            "profile": self.profile
            if self.profile
            in {"automatic", "custom", "quality", "balanced", "efficiency"}
            else "custom",
            "driver": Settings().get("player/video_driver").value,
            "auto_max_height": Settings().get("streaming/auto_max_height"),
            "stages": [],
        }
        self.report["effective_profile"] = performance.effective(self.report["profile"])
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.finished.connect(self.cleanup)
        self.idle()
        self.refresh()
        self.timer.start(1000)

    def idle(self):
        self.run.setText(translate("Performance", "Run performance benchmark"))
        self.run.setEnabled(
            not self.ctx.video_blocks and not self.ctx.commands.is_playlist_saved()
        )

    def toggle(self):
        if self.ids:
            self.stop("cancelled")
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            translate("Performance", "Select a local video"),
            "",
            "Video (*.mp4 *.mkv *.webm *.mov)",
        )
        if path and Path(path).is_file() and not self.ctx.video_blocks:
            self.start(Path(path))

    def start(self, path):
        self.results.clear()
        self.path = path
        self.report["stages"] = []
        self.report["benchmark"] = "running"
        self.run.setText(translate("Performance", "Stop benchmark"))
        self.stage(0)

    def stage(self, index):
        self.index = index
        self.started = monotonic()
        self.ready = None
        self.positions = {}
        self.last_motion = {}
        self.moved = set()
        self.status.setText(
            translate("Performance", "Loading %1 tiles…").replace(
                "%1", str(STAGES[index])
            )
        )
        try:
            videos = [
                Video(
                    uri=self.path,
                    is_muted=True,
                    end_action=VideoEndAction.LOOP_FILE,
                    playback_state=VideoInitialState.PLAYING,
                )
                for _ in range(STAGES[index] - len(self.ids))
            ]
        except ValueError:
            self.stop("failed")
            return
        self.ids.update(str(v.id) for v in videos)
        self.ctx.commands.add_videos_to_layout(videos)

    def stop(self, outcome):
        ids, self.ids = self.ids, set()
        self.report["benchmark"] = outcome
        self.status.setText(
            {
                "complete": translate(
                    "Performance",
                    "Benchmark complete. Export the report to keep the results.",
                ),
                "failed": translate(
                    "Performance",
                    "The grid could not play every tile. Try a longer local clip in an empty, automatic grid.",
                ),
                "cancelled": translate("Performance", "Benchmark stopped."),
            }[outcome]
        )
        self.ctx.commands.remove_video_blocks(ids)
        self.idle()

    def cleanup(self):
        self.timer.stop()
        if self.ids:
            self.stop("cancelled")
        self.monitor.gpu.close()

    def measure(self, blocks, sample):
        now = monotonic()
        if {b.video_id for b in blocks} != self.ids or any(b.is_error for b in blocks):
            self.stop("failed")
            return
        for b in blocks:
            if b.is_video_initialized and not b.video_params.is_paused:
                if self.positions.setdefault(b.video_id, b.time) != b.time:
                    self.moved.add(b.video_id)
                    self.positions[b.video_id] = b.time
                    self.last_motion[b.video_id] = now
        if self.ready is None:
            if now - self.started > 60:
                self.stop("failed")
            elif self.moved == self.ids:
                self.ready = now
                self.report["stages"].append(
                    {
                        "tiles": len(blocks),
                        "grid_ready_ms": round((now - self.started) * 1000),
                        "samples": [{"seconds": 0, **sample}],
                    }
                )
            return
        elapsed = now - self.ready
        self.report["stages"][-1]["samples"].append(
            {"seconds": round(elapsed, 2), **sample}
        )
        self.status.setText(
            translate("Performance", "%1 tiles · %2 seconds remaining")
            .replace("%1", str(len(blocks)))
            .replace("%2", str(max(0, SECONDS - int(elapsed))))
        )
        if any(now - t > 5 for t in self.last_motion.values()):
            self.stop("failed")
            return
        if elapsed >= SECONDS:
            stage = self.report["stages"][-1]
            summary = stage["summary"] = summarize(stage["samples"])
            row = (
                translate(
                    "Performance",
                    "%1 tiles · CPU %2% · GPU decode %3 · %4 MiB · %5 drops · %6 stalls",
                )
                .replace("%1", str(len(blocks)))
                .replace("%2", str(summary.get("cpu_percent", "—")))
                .replace(
                    "%3",
                    f"{summary['gpu_videodecode_percent']}%"
                    if "gpu_videodecode_percent" in summary
                    else "—",
                )
                .replace("%4", str(summary.get("rss_mib", "—")))
                .replace("%5", str(summary.get("drops", "—")))
                .replace("%6", str(summary.get("stalls", "—")))
            )
            self.results.setText((self.results.text() + "\n" + row).strip())
            if self.index + 1 == len(STAGES):
                self.stop("complete")
            else:
                self.stage(self.index + 1)

    def refresh(self):
        blocks = [b for b in self.ctx.video_blocks if not b.is_closing]
        tiles = [tile_report(b) for b in blocks]
        usage = self.monitor.sample()
        self.report["current"] = {"resources": usage, "tiles": tiles}
        hardware = sum(t.get("decoder") not in (None, "no") for t in tiles)

        def percent(key):
            return f"{usage[key]}%" if key in usage else "—"

        memory_line = ""
        if any(
            k in usage
            for k in ("private_mib", "gpu_dedicated_mib", "gpu_shared_mib", "handles")
        ):
            memory_line = "\n" + (
                translate(
                    "Performance",
                    "Private memory %1 MiB · Dedicated GPU %2 MiB · Shared GPU %3 MiB · Handles %4",
                )
                .replace("%1", str(usage.get("private_mib", "—")))
                .replace("%2", str(usage.get("gpu_dedicated_mib", "—")))
                .replace("%3", str(usage.get("gpu_shared_mib", "—")))
                .replace("%4", str(usage.get("handles", "—")))
            )
        self.info.setText(
            translate(
                "Performance",
                "%1 · %2 · %3 confirmed hardware decoders / %4 tiles\nCPU %5 · RAM %6 MiB · GPU decode %7 · GPU 3D %8 · Receive %9 Mbps · Browser processes %10",
            )
            .replace("%10", str(usage["browser_processes"]))
            .replace("%1", self.report["hardware"])
            .replace("%2", performance.effective(self.report["profile"]))
            .replace("%3", str(hardware))
            .replace("%4", str(len(tiles)))
            .replace("%5", percent("cpu_percent"))
            .replace("%6", str(usage["rss_mib"]))
            .replace("%7", percent("gpu_videodecode_percent"))
            .replace("%8", percent("gpu_3d_percent"))
            .replace("%9", str(usage.get("system_receive_mbps", "—")))
            + memory_line
        )
        self.table.setRowCount(len(tiles))
        for i, t in enumerate(tiles):
            size = (
                f"{t['width']} x {t['video_height']}"
                if "width" in t and "video_height" in t
                else "—"
            )
            decoder = t.get("decoder")
            row = (
                i + 1,
                self.states[t["state"]],
                size,
                t.get("codec"),
                "CPU" if decoder == "no" else decoder,
                t.get("drops"),
                t.get("stalls"),
                t.get("first_frame_ms"),
            )
            for j, value in enumerate(row):
                text = str(value) if value is not None else "—"
                item = self.table.item(i, j)
                if item is None:
                    self.table.setItem(i, j, QTableWidgetItem(text))
                elif item.text() != text:
                    item.setText(text)
        if self.ids:
            self.measure(blocks, self.report["current"])

    def export(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            translate("Performance", "Export performance report"),
            "gridplayer-performance.json",
            "JSON (*.json)",
        )
        if path:
            try:
                Path(path).write_text(
                    json.dumps(self.report, indent=2), encoding="utf-8"
                )
            except OSError:
                QMessageBox.warning(
                    self,
                    self.windowTitle(),
                    translate("Performance", "Could not save report."),
                )
