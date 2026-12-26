import socketserver
from http.server import ThreadingHTTPServer


class LocalHTTPServer(ThreadingHTTPServer):
    """An HTTP server on this machine, started without looking up its host's
    name, as HTTPServer does: on a Mac whose lookup goes unanswered that took
    35 s (GitHub's, 2026-11-19), the first stream waiting on it."""

    # Many cells ask at once. Python's 5 left the rest to try again a second
    # later
    request_queue_size = 128

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]
