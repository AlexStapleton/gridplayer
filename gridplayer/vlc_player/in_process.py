"""VLC run in the app's own process, on a thread of its player's."""

from collections.abc import Callable


class StartsInProcess:
    """A player whose thread starts VLC, while whoever made it waits to hear
    that it has: see wait_for_init."""

    # VLC wouldn't start, for an option it doesn't know most of all: told once
    # there is a video to tell it of
    is_start_failed = False

    def _is_started(self, start: Callable[[], None]) -> bool:
        try:
            start()
        except Exception:
            self._log.critical("VLC failed to start", exc_info=True)
            self.is_start_failed = True

            if self._instance is not None and self._instance.vlc_instance is not None:
                self._instance.cleanup_instance()
        finally:
            # whatever became of it: the wait has no end of its own
            self._instance_ready_event.set()

        return not self.is_start_failed
