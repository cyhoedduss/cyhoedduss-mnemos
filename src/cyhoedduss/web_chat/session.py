"""Sequential conversation worker for CYHOEDDUSS Web Chat."""

from .. import error_log
import contextlib
import queue
import threading


class WebChatSession:
    """Process browser messages sequentially through an application callback."""

    def __init__(self, on_message, max_pending=1):
        if not callable(on_message):
            raise TypeError("on_message must be callable.")

        if (
            not isinstance(max_pending, int)
            or isinstance(max_pending, bool)
            or max_pending < 1
        ):
            raise ValueError("max_pending must be a positive integer.")

        self._on_message = on_message
        self._jobs = queue.Queue(maxsize=max_pending)
        self._max_pending = max_pending
        self._outstanding = 0
        self._lock = threading.Lock()
        self._exit_requested = threading.Event()
        self._started = False
        self._closed = False

        self._worker = threading.Thread(
            target=self._run,
            name="cyhoedduss-web-chat-worker",
            daemon=False,
        )

    @property
    def busy(self):
        with self._lock:
            return self._outstanding > 0

    @contextlib.contextmanager
    def if_idle(self):
        """Tahan submit() selama blok berjalan; hasilkan True jika tidak ada job."""
        with self._lock:
            yield self._outstanding == 0

    @property
    def exit_requested(self):
        return self._exit_requested.is_set()

    @property
    def is_alive(self):
        return self._worker.is_alive()

    def start(self):
        with self._lock:
            if self._started or self._closed:
                raise RuntimeError("Session cannot be started.")

            self._started = True
            self._worker.start()

    def submit(self, message, timeout=None):
        if not isinstance(message, str):
            raise ValueError("Message must be text.")

        if not message.strip():
            raise ValueError("Message cannot be empty.")

        if len(message) > 4096:
            raise ValueError("Message is too long.")

        completed = threading.Event()
        job = {
            "message": message,
            "completed": completed,
            "error": None,
        }

        with self._lock:
            if not self._started or self._closed:
                return False

            if self._exit_requested.is_set():
                return False

            if self._outstanding >= self._max_pending:
                return False

            try:
                self._jobs.put_nowait(job)
            except queue.Full:
                return False

            self._outstanding += 1

        if not completed.wait(timeout):
            return False

        if job["error"] is not None:
            raise job["error"]

        return True

    def request_exit(self):
        with self._lock:
            if self._closed:
                return False

            self._exit_requested.set()
            return True

    def _run(self):
        while True:
            if self._exit_requested.is_set() and self._jobs.empty():
                return

            try:
                job = self._jobs.get(timeout=0.1)
            except queue.Empty:
                continue

            try:
                self._on_message(job["message"])
            except Exception as exc:
                error_log.capture_error(exc, "web.session")
                job["error"] = exc
            finally:
                with self._lock:
                    self._outstanding -= 1

                job["completed"].set()
                self._jobs.task_done()

    def close(self):
        with self._lock:
            if self._closed:
                return

            self._closed = True
            self._exit_requested.set()

        if self._started:
            self._worker.join()

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
