"""VLC's frames painted by the app, both software drivers' way: each written into
memory shared with it, and copied out as it is about to be shown."""

from PyQt6.QtCore import QTimer


class ShowsSharedFrames:
    """The part of a driver that takes the frames out. What it is mixed into has
    `_shared_memory`, `_width`, `_height`, `_frame_reader` and `_image_dest`."""

    # copied on the next turn of the event loop: frames that come faster than the
    # window shows them are never copied at all
    _show_scheduled = False

    # Nor are those of a cell nobody sees, one Single Mode leaves out or in a
    # minimized window: 8 MB each at 1080p. The last of them is taken as it is seen
    _is_on_show = True
    _is_frame_waiting = False

    def set_on_show(self, is_on_show: bool) -> None:
        self._is_on_show = is_on_show

        if is_on_show:
            self.take_waiting_frame()

    def take_waiting_frame(self) -> None:
        """At once, for the picture to be there as its cell is painted."""

        if self._is_frame_waiting:
            self._show_frame()

    def _schedule_show(self):
        if not self._is_on_show:
            self._is_frame_waiting = True
            return

        if self._show_scheduled:
            return

        self._show_scheduled = True
        QTimer.singleShot(0, self._show_frame)

    def _show_frame(self):
        self._show_scheduled = False
        self._is_frame_waiting = False

        # the pipe thread can move these on while we copy
        shared_memory, width, height = self._shared_memory, self._width, self._height
        if shared_memory is None or not width or not height:
            return

        try:
            frame = self._frame_reader.read(shared_memory, width, height)
        except (AttributeError, RuntimeError):
            self._log.warning("Shared memory is cleared already")
            return

        if frame is not None:
            self._image_dest.present_rgb32(frame, width, height)


class PaintsSharedFrames:
    """The frame of such a driver, which knows whether it is seen."""

    def update_on_show(self) -> None:
        self.video_driver.set_on_show(
            self.isVisible() and not self.window().isMinimized()
        )

    def showEvent(self, event):
        super().showEvent(event)

        self.update_on_show()

    def hideEvent(self, event):
        super().hideEvent(event)

        self.update_on_show()

    def shown_frame_image(self):
        self.video_driver.take_waiting_frame()

        return super().shown_frame_image()
