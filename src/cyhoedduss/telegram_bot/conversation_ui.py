"""Telegram conversation adapter for CYHOEDDUSS."""

import re
import threading


_ANSI_PATTERN = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
TELEGRAM_MESSAGE_LIMIT = 4000


def split_telegram_message(text, limit=TELEGRAM_MESSAGE_LIMIT):
    """Split text into chunks safely below Telegram's 4096-char limit."""
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ValueError("limit must be a positive integer.")

    value = str(text or "").strip()
    if not value:
        return []

    chunks = []
    remaining = value

    while len(remaining) > limit:
        window = remaining[:limit]
        split_at = window.rfind("\n\n")
        if split_at < limit // 3:
            split_at = window.rfind("\n")
        if split_at < limit // 3:
            split_at = window.rfind(" ")
        if split_at < limit // 3:
            split_at = limit

        part = remaining[:split_at].rstrip()
        if part:
            chunks.append(part)
        remaining = remaining[split_at:].lstrip()

    if remaining:
        chunks.append(remaining)

    return chunks


class TelegramConversationUI:
    """Thread-safe output buffer adapter for Telegram Bot turns."""

    _INTERNAL_PREFIXES = (
        "Percakapan Telegram Bot dimulai.",
        "Vault terkunci;",
        "Migrasi HISTORY diperlukan;",
        "PERINGATAN:",
        "Waktu respons:",
        "Token:",
    )

    def __init__(self):
        self._lock = threading.Lock()
        self._messages = []
        self._stream_chunks = []
        self._streaming = False
        self._closed = False

    @staticmethod
    def _clean(value):
        return _ANSI_PATTERN.sub("", str(value))

    def write(self, value="", compact=False):
        del compact
        if value is None or not str(value):
            return

        cleaned = self._clean(value)
        if cleaned.lstrip().startswith(self._INTERNAL_PREFIXES):
            return

        with self._lock:
            if not self._closed:
                self._messages.append(cleaned)

    def begin_stream(self, prefix=""):
        del prefix
        with self._lock:
            if self._closed or self._streaming:
                return False
            self._stream_chunks = []
            self._streaming = True
            return True

    def write_stream(self, chunk):
        if not chunk:
            return

        with self._lock:
            if self._closed or not self._streaming:
                return
            self._stream_chunks.append(self._clean(chunk))

    def finish_stream(self):
        with self._lock:
            if self._closed or not self._streaming:
                return
            combined = "".join(self._stream_chunks).strip()
            self._stream_chunks = []
            self._streaming = False
            if combined:
                self._messages.append(combined)

    def drain_messages(self):
        """Return and clear buffered messages, split for Telegram limits."""
        with self._lock:
            if self._streaming and self._stream_chunks:
                combined = "".join(self._stream_chunks).strip()
                self._stream_chunks = []
                self._streaming = False
                if combined:
                    self._messages.append(combined)

            raw = list(self._messages)
            self._messages.clear()

        merged = "\n\n".join(item.strip() for item in raw if item.strip())
        return split_telegram_message(merged)

    def set_status(self, status):
        del status

    def set_vault_status(self, status):
        del status

    def set_memory_status(self, status):
        del status

    def suspend_call(self, fn, *args, **kwargs):
        return fn(*args, **kwargs)

    def close(self):
        with self._lock:
            self._closed = True
            self._streaming = False
            self._stream_chunks.clear()
            self._messages.clear()
