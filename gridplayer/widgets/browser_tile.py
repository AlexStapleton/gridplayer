"""Temporary browser controls painted inside a loading cell's overlay."""

from PyQt6.QtCore import QRect, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPixmap,
    QWheelEvent,
)
from PyQt6.QtWidgets import QHBoxLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from gridplayer.utils.qt import translate
from gridplayer.utils.url_resolve.resolver_browser import BrowserSession


class _Preview(QWidget):
    def __init__(self, parent: QWidget, session: BrowserSession) -> None:
        super().__init__(parent)
        self.session = session
        self.image = QPixmap()
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _area(self) -> QRect:
        size = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        area = QRect(self.rect().topLeft(), size)
        area.moveCenter(self.rect().center())
        return area

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        if self.image.isNull():
            painter.setPen(Qt.GlobalColor.white)
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                translate("BrowserDiscovery", "Opening page…"),
            )
        else:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(self._area(), self.image)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        area = self._area()
        point = event.position().toPoint()
        if event.button() == Qt.MouseButton.LeftButton and area.contains(point):
            self.session.send(
                "click",
                (point.x() - area.x()) / area.width(),
                (point.y() - area.y()) / area.height(),
            )
        event.accept()

    def wheelEvent(self, event: QWheelEvent) -> None:
        area = self._area()
        if area.contains(event.position().toPoint()):
            self.session.send(
                "scroll",
                (event.position().x() - area.x()) / area.width(),
                -event.angleDelta().y(),
            )
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        keys = {
            Qt.Key.Key_Space: "Space",
            Qt.Key.Key_Return: "Enter",
            Qt.Key.Key_Down: "ArrowDown",
            Qt.Key.Key_Up: "ArrowUp",
            Qt.Key.Key_Escape: "Escape",
        }
        key = keys.get(event.key())
        if key:
            self.session.send(key)
        event.accept()


class BrowserTile(QWidget):
    stopped = pyqtSignal()

    def __init__(self, parent: QWidget, session: BrowserSession) -> None:
        super().__init__(parent)
        self.setAutoFillBackground(True)
        self.session = session
        self.preview = _Preview(self, session)
        self._last = b""
        self._labels: tuple[str, ...] = ()
        self._index = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.play = QPushButton(
            translate("BrowserDiscovery", "Waiting for streams…"), self
        )
        self.play.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.play.setEnabled(False)
        self.play.clicked.connect(self._play)
        row.addWidget(self.play, 1)
        self.next_source = QPushButton("→", self)
        self.next_source.setToolTip(translate("BrowserDiscovery", "Next stream"))
        self.next_source.setFixedWidth(32)
        self.next_source.clicked.connect(self._next)
        self.next_source.hide()
        row.addWidget(self.next_source)
        self.stop = QPushButton(translate("BrowserDiscovery", "Stop"), self)
        self.stop.clicked.connect(self.stopped)
        row.addWidget(self.stop)
        layout.addWidget(self.preview, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(100)

    def refresh(self) -> None:
        if self.session.finished.is_set():
            self.timer.stop()
            self.hide()
            self.preview.image = QPixmap()
            self._last = self.session.frame = b""
            return
        frame = self.session.frame
        if frame is not self._last:
            self._last = frame
            if self.preview.image.loadFromData(frame):
                self.preview.update()
        labels = self.session.labels
        if labels is not self._labels:
            self._labels = labels
            self._index = 0
            self.play.setEnabled(bool(labels))
            self.next_source.setVisible(len(labels) > 1)
            self._label()

    def _label(self) -> None:
        if not self._labels:
            title = translate("BrowserDiscovery", "Waiting for streams…")
        elif self._index:
            title = self._labels[self._index - 1]
        else:
            title = (
                translate("BrowserDiscovery", "Play detected stream")
                + f" ({len(self._labels)})"
            )
        self.play.setText(title)
        self.play.setToolTip(title)

    def _next(self) -> None:
        self.session.selecting.set()
        self._index = (self._index + 1) % (len(self._labels) + 1)
        self._label()

    def _play(self) -> None:
        self.session.choice = self._labels, self._index
