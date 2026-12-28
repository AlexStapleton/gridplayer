from threading import Lock

from gridplayer.models.stream import Stream
from gridplayer.player.managers.base import ManagerBase


class StreamProxyManager(ManagerBase):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        self._stream_proxy_lock = Lock()
        self._stream_proxy = None

    @property
    def stream_proxy(self):
        with self._stream_proxy_lock:
            if self._stream_proxy is None:
                # the proxy is built on streamlink, which is slow to import,
                # and most sessions never play a stream through it
                from gridplayer.utils.stream_proxy.stream_proxy import StreamProxy

                self._stream_proxy = StreamProxy(parent=self)
                self._stream_proxy.start()

        return self._stream_proxy

    @property
    def commands(self):
        return {
            "add_stream": self.cmd_add_stream,
            "release_stream": self.cmd_release_stream,
            "stream_sample": self.cmd_stream_sample,
            "stream_failure": self.cmd_stream_failure,
            "renewed_streams": self.cmd_renewed_streams,
        }

    def cmd_add_stream(self, stream: Stream) -> str:
        return self.stream_proxy.add_stream(stream)

    def cmd_release_stream(self, url: str):
        with self._stream_proxy_lock:
            proxy = self._stream_proxy
        if proxy:
            proxy.server.release_stream(url)

    def cmd_renewed_streams(self, url):
        with self._stream_proxy_lock:
            proxy = self._stream_proxy
        return proxy.server.renewed_streams(url) if proxy else None

    def cmd_stream_sample(self, url):
        with self._stream_proxy_lock:
            proxy = self._stream_proxy
        return proxy.server.sample_of(url) if proxy else None

    def cmd_stream_failure(self, url: str):
        """What the stream behind a URL of the proxy's last could not be
        fetched for, None for nothing; never starting the proxy to say."""

        with self._stream_proxy_lock:
            proxy = self._stream_proxy

        if proxy is None:
            return None

        return proxy.server.failure_of(url)

    def cleanup(self):
        if self._stream_proxy is not None:
            self._stream_proxy.cleanup()
            self._stream_proxy = None
