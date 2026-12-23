"""Log error terpusat (JSON Lines). Logger ini tidak boleh membuat aplikasi crash."""
import hashlib
import json
import logging
import os
import re
import time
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
    text = " ".join(text.replace(str(Path.home()), "~").split())
    return "".join(c for c in text if c.isprintable())[:limit]


class ErrorLog:
    def __init__(self, path=None):
        self.path = Path(path) if path else (
            Path.home() / ".local" / "state" / "cyhoedduss" / "logs" / "errors.jsonl")
        self._handler = None
        self._counts = {}
        self._run = f"{os.getpid()}-{time.time_ns()}"
        self._lock = threading.RLock()

    def _write(self, entry):
        if self._handler is None:
            os.close(_open_audit_directory(self.path.parent, create=True))
            self._handler = SecureRotatingFileHandler(
                self.path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
            self._handler.setFormatter(logging.Formatter("%(message)s"))
        line = json.dumps(entry, ensure_ascii=False)
        self._handler.emit(logging.makeLogRecord({"msg": line}))

    def capture(self, exc, source="app", message=None, *, kind=None, where=None, trace=None):
        """Catat error; kembalikan ID (mis. E-3fa91c) atau None."""
        try:
            frames = traceback.extract_tb(getattr(exc, "__traceback__", None))
            trace = trace or [f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in frames][-8:]
            own = [f for f in frames if "cyhoedduss" in f.filename]
            last = (own or frames or [None])[-1]
            where = where or (f"{Path(last.filename).name}:{last.name}" if last else "?")
            kind = kind or (type(exc).__name__ if exc is not None else "LogError")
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
                    "count": count, "run": self._run, "trace": trace,
                })
            return error_id
        except Exception:
            return None


def capture_client(payload):
    """Catat error dari browser. Semua isinya dianggap tidak tepercaya."""
    def clean(key, limit):
        value = payload.get(key)
        if not isinstance(value, (str, int)):
            return ""
        # Buang query string agar token sesi tidak ikut tercatat.
        return sanitize(re.sub(r"\?[^\s:)]*", "", str(value)[:4000]), limit)

    stack = payload.get("stack")
    lines = str(stack)[:4000].splitlines() if isinstance(stack, str) else []
    trace = [sanitize(re.sub(r"\?[^\s:)]*", "", line), 160) for line in lines[:8]]
    where = f"{clean('file', 80).rsplit('/', 1)[-1] or '?'}:{clean('line', 8) or '?'}"
    return _log.capture(None, "web.js", clean("message", 300) or "tanpa pesan",
                        kind=clean("kind", 40) or "Error", where=where, trace=trace)


def _files(path):
    return [path.with_name(f"{path.name}.{i}") for i in (3, 2, 1)] + [path]


def read_entries(path):
    entries = []
    for file in _files(path):
        try:
            if file.is_symlink():
                continue
            lines = file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                entry = json.loads(line)
                if isinstance(entry, dict) and "id" in entry:
                    entries.append(entry)
            except ValueError:
                pass
    return entries


_log = ErrorLog()


def clear_logs():
    with _log._lock:
        _log._counts.clear()
        for file in _files(_log.path):
            file.unlink(missing_ok=True)


def format_logs(error_id=None, limit=10):
    groups = {}
    for entry in read_entries(_log.path):
        group = groups.pop(entry["id"], {"runs": {}})
        run = entry.get("run", "")
        group["runs"][run] = max(entry.get("count", 1), group["runs"].get(run, 0))
        group["last"] = entry
        groups[entry["id"]] = group  # urutan: yang terbaru di akhir

    def total(group):
        value = sum(group["runs"].values())
        return f"{value}+" if max(group["runs"].values()) >= 10 else str(value)

    if error_id:
        wanted = error_id.strip().lower()
        for key, group in groups.items():
            if key.lower() == wanted:
                e = group["last"]
                return "\n".join(
                    [f"{key} ({total(group)}x) {e.get('source')}",
                     f"Waktu : {e.get('ts')}",
                     f"Jenis : {e.get('type')} di {e.get('where')}",
                     f"Pesan : {e.get('msg')}", "Jejak :"]
                    + [f"  {line}" for line in e.get("trace", [])])
        return f"ID {sanitize(error_id, 20)} tidak ditemukan."
    if not groups:
        return "Belum ada error tercatat."
    rows = [f"{key} {total(g)}x {g['last'].get('source')} "
            f"{g['last'].get('type')}: {str(g['last'].get('msg'))[:60]}"
            for key, g in list(groups.items())[::-1][:limit]]
    return "\n".join(rows + ["", "Detail: /logs ID | Hapus: /logs clear"])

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
