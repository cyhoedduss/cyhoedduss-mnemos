"""Secure loopback-only HTTP server for CYHOEDDUSS Web Chat."""

import secrets
import threading
from http.server import ThreadingHTTPServer


class LocalWebChatServer:
    """Manage a local HTTP server bound exclusively to loopback."""

    HOST = "127.0.0.1"

    def __init__(self, handler_class, token=None):
        if token is None:
            token = secrets.token_urlsafe(32)
        if not isinstance(token, str) or not token:
            raise ValueError("A valid session token is required.")

        self.token = token
        self._server = ThreadingHTTPServer(
            (self.HOST, 0),
            handler_class,
        )
        self._server.daemon_threads = False
        self._server.block_on_close = True
        self._thread = None
        self._stop_lock = threading.Lock()
        self._stopped = False

    @property
    def address(self):
        host, port = self._server.server_address[:2]
        return host, port

    @property
    def url(self):
        host, port = self.address
        return f"http://{host}:{port}/?token={self.token}"

    def start(self):
        if self._thread is not None:
            raise RuntimeError("Web Chat server has already been started.")

        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="cyhoedduss-web-chat",
            daemon=True,
        )
        self._thread.start()
        return self.url

    def stop(self):
        with self._stop_lock:
            if self._stopped:
                return
            self._stopped = True

        if self._thread is not None:
            self._server.shutdown()
            self._thread.join()

        self._server.server_close()

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.stop()
