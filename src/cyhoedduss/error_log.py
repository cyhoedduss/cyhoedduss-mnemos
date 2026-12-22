"""Log error terpusat (JSON Lines). Logger ini tidak boleh membuat aplikasi crash."""
import hashlib
import json
import logging
import re
import sys
import threading
import traceback
from datetime import datetime, timezone
from pathlib import Path

from .secure_logging import SecureRotatingFileHandler, _open_audit_directory

_SECRETS = (
    re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)\b(api[_-]?key|token|secret|password|passphrase|authorization|cookie|key)"
               r"([\"']?\s*[=:]\s*[\"']?)[^\s\"'&,}]+"),
    re.compile(r"\b(?:sk-|gsk_|AIza|ghp_|github_pat_)[A-Za-z0-9_-]{8,}"),
    re.compile(r"\b\d{6,}:[A-Za-z0-9_-]{30,}"),
)


def sanitize(text, limit=300):
    text = str(text)[:4000]
    text = _SECRETS[0].sub(r"\1 [REDACTED]", text)
    text = _SECRETS[1].sub(r"\1\2[REDACTED]", text)
    for pattern in _SECRETS[2:]:
        text = pattern.sub("[REDACTED]", text)
    return " ".join(text.replace(str(Path.home()), "~").split())[:limit]


class ErrorLog:
    def __init__(self, path=None):
        self.path = Path(path) if path else (
            Path.home() / ".local" / "state" / "cyhoedduss" / "logs" / "errors.jsonl")
        self._handler = None
        self._counts = {}
        self._lock = threading.RLock()

    def _write(self, entry):
        if self._handler is None:
            import os
            os.close(_open_audit_directory(self.path.parent, create=True))
            self._handler = SecureRotatingFileHandler(
                self.path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
            self._handler.setFormatter(logging.Formatter("%(message)s"))
        line = json.dumps(entry, ensure_ascii=False)
        self._handler.emit(logging.makeLogRecord({"msg": line}))

    def capture(self, exc, source="app", message=None):
        """Catat error; kembalikan ID (mis. E-3fa91c) atau None."""
        try:
            frames = traceback.extract_tb(getattr(exc, "__traceback__", None))
            trace = [f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in frames][-8:]
            own = [f for f in frames if "cyhoedduss" in f.filename]
            last = (own or frames or [None])[-1]
            where = f"{Path(last.filename).name}:{last.name}" if last else "?"
            kind = type(exc).__name__ if exc is not None else "LogError"
            key = f"{source}|{kind}|{where}"
            error_id = "E-" + hashlib.sha256(key.encode()).hexdigest()[:6]
            with self._lock:
                count = self._counts.get(error_id, 0) + 1
                self._counts[error_id] = count
                # Error berulang hanya ditulis pada ke-1, 10, 100, 1000, ...
                if str(count).rstrip("0") != "1":
                    return error_id
                self._write({
                    "id": error_id,
                    "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "source": source, "type": kind, "where": where,
                    "msg": sanitize(message if message is not None else exc),
                    "count": count, "trace": trace,
                })
            return error_id
        except Exception:
            return None


_log = ErrorLog()
_installed = False


def capture_error(exc, source="app", message=None):
    return _log.capture(exc, source, message)


class _AsyncioFilter(logging.Filter):
    """Menyalin error asyncio tanpa mengubah output bawaannya."""
    def filter(self, record):
        if record.levelno >= logging.ERROR:
            exc = record.exc_info[1] if record.exc_info else None
            capture_error(exc, "asyncio", record.getMessage())
        return True


def install_hooks():
    global _installed
    if _installed:
        return
    _installed = True
    previous_sys = sys.excepthook
    previous_thread = threading.excepthook
    previous_unraisable = sys.unraisablehook

    def on_crash(kind, exc, tb):
        if not issubclass(kind, KeyboardInterrupt):
            error_id = capture_error(exc.with_traceback(tb), "crash")
            if error_id:
                print(f"[log error: {error_id}]", file=sys.stderr)
        previous_sys(kind, exc, tb)

    def on_thread(args):
        if args.exc_value is not None and not issubclass(args.exc_type, SystemExit):
            name = args.thread.name if args.thread else "?"
            capture_error(args.exc_value, "thread",
                          f"{name}: {args.exc_value}")
        previous_thread(args)

    def on_unraisable(args):
        capture_error(args.exc_value, "unraisable")
        previous_unraisable(args)

    sys.excepthook = on_crash
    threading.excepthook = on_thread
    sys.unraisablehook = on_unraisable
    logging.getLogger("asyncio").addFilter(_AsyncioFilter())
