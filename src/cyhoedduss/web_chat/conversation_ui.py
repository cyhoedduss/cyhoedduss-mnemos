"""Browser conversation adapter for CYHOEDDUSS Web Chat."""

from collections import deque
import re
import threading
import uuid


_ANSI_PATTERN = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


class WebChatConversationUI:
    """Thread-safe, bounded event adapter for browser conversations."""

    is_remote = True

    def __init__(self, max_events=2000):
        if (
            not isinstance(max_events, int)
            or isinstance(max_events, bool)
            or max_events < 1
        ):
            raise ValueError("max_events must be a positive integer.")

        self._events = deque()
        self._max_events = max_events
        self._lock = threading.Lock()
        self._streaming = False
        self._closed = False
        self._next_id = 1
        self._dropped_events = 0
        self._pending_confirms = {}
        self._cancel_callback = None
        self._undo_handler = None

    @staticmethod
    def _clean(value):
        return _ANSI_PATTERN.sub("", str(value))

    def _publish_locked(self, event):
        if self._closed:
            return False

        if len(self._events) >= self._max_events:
            self._events.popleft()
            self._dropped_events += 1

        event["id"] = self._next_id
        self._next_id += 1
        self._events.append(event)
        return True

    _INTERNAL_PREFIXES = (
        "Percakapan Web Chat dimulai.",
        "Vault terkunci;",
        "Migrasi HISTORY diperlukan;",
        "Waktu respons:",
    )

    def write_user(self, value=""):
        if value is None or not str(value):
            return

        cleaned = self._clean(value)
        with self._lock:
            self._publish_locked({
                "type": "user_message",
                "text": cleaned,
            })

    def write(self, value="", compact=False, internal=False):
        if internal or value is None or not str(value):
            return

        cleaned = self._clean(value)
        stripped = cleaned.lstrip()
        if stripped.startswith(self._INTERNAL_PREFIXES):
            return
        if re.fullmatch(r"[a-z0-9_]+\s*>", stripped.strip()):
            return

        with self._lock:
            self._publish_locked({
                "type": "output",
                "text": cleaned,
                "compact": bool(compact),
            })

    def begin_stream(self, prefix=""):
        with self._lock:
            if self._closed or self._streaming:
                return False

            published = self._publish_locked({
                "type": "stream_start",
                "text": "",
            })

            if published:
                self._streaming = True

            return published

    def write_stream(self, chunk):
        if not chunk:
            return

        with self._lock:
            if self._closed or not self._streaming:
                return

            self._publish_locked({
                "type": "stream_chunk",
                "text": self._clean(chunk),
            })

    def finish_stream(self):
        with self._lock:
            if self._closed or not self._streaming:
                return

            self._publish_locked({
                "type": "stream_end",
                "text": "",
            })
            self._streaming = False

    def stream_text_smooth(self, text, prefix=""):
        """Emit a completed response as stream events for smooth browser reveal."""
        raw = self._clean(text) if text is not None else ""
        if not raw:
            return
        if not self.begin_stream(prefix):
            self.write(raw)
            return
        try:
            self.write_stream(raw)
        finally:
            self.finish_stream()

    def drain(self, limit=100):
        """Return events in order, including an explicit overflow marker."""
        if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or not 1 <= limit <= 500
        ):
            raise ValueError("Limit must be between 1 and 500.")

        with self._lock:
            result = []

            if self._dropped_events:
                result.append({
                    "type": "event_gap",
                    "dropped": self._dropped_events,
                })
                self._dropped_events = 0

            while self._events and len(result) < limit:
                result.append(self._events.popleft())

            return result

    def set_status(self, status):
        with self._lock:
            self._publish_locked({
                "type": "status",
                "text": self._clean(status),
            })

    def set_vault_status(self, status):
        with self._lock:
            self._publish_locked({
                "type": "vault_status",
                "text": self._clean(status),
            })

    def set_memory_status(self, status):
        with self._lock:
            self._publish_locked({
                "type": "memory_status",
                "text": self._clean(status),
            })

    def set_model(self, provider=None, model=None):
        parts = [
            self._clean(p).strip()
            for p in (provider, model)
            if p and self._clean(p).strip()
        ]
        with self._lock:
            self._publish_locked({
                "type": "provider_label",
                "text": " · ".join(parts),
            })

    def begin_activity(self, label="Agent berpikir..."):
        with self._lock:
            self._publish_locked({
                "type": "activity_start",
                "text": self._clean(label or "Agent berpikir..."),
            })

    def update_activity(self, label):
        with self._lock:
            self._publish_locked({
                "type": "activity_update",
                "text": self._clean(label or ""),
            })

    def record_tool_call(self, name, detail="", ts=""):
        with self._lock:
            self._publish_locked({
                "type": "tool_call",
                "name": self._clean(name or ""),
                "detail": self._clean(detail or ""),
                "ts": self._clean(ts or ""),
            })

    def stop_activity(self):
        with self._lock:
            self._publish_locked({
                "type": "activity_end",
                "text": "",
            })

    def clear_messages(self):
        with self._lock:
            self._streaming = False
            self._publish_locked({
                "type": "clear_messages",
            })

    def confirm(self, tool_name, preview="", arguments=None, timeout=60.0, choices=None, reason=""):
        """Request tool confirmation via browser dialog and wait up to timeout."""
        del arguments
        from ..permission_policy import PermissionChoice

        confirm_id = uuid.uuid4().hex[:12]
        choice_list = [c.value if isinstance(c, PermissionChoice) else str(c) for c in (choices or ())]
        entry = {"event": threading.Event(), "allowed": False, "choice": PermissionChoice.DENY}
        with self._lock:
            if self._closed:
                return PermissionChoice.DENY if choices is not None else False
            self._pending_confirms[confirm_id] = entry
            event_payload = {
                "type": "confirm_request",
                "confirm_id": confirm_id,
                "tool": self._clean(tool_name or ""),
                "preview": self._clean(preview or ""),
                "timeout": int(timeout),
            }
            if choice_list:
                event_payload["choices"] = choice_list
            if reason:
                event_payload["reason"] = self._clean(reason)
            self._publish_locked(event_payload)

        finished = entry["event"].wait(timeout=max(0.1, float(timeout)))
        with self._lock:
            self._pending_confirms.pop(confirm_id, None)
            if not finished:
                self._publish_locked({
                    "type": "confirm_resolved",
                    "confirm_id": confirm_id,
                    "allowed": False,
                    "reason": "timeout",
                })
                return None
            if choices is not None:
                return entry["choice"]
            return bool(entry["allowed"])

    def resolve_confirm(self, confirm_id, allow, choice=None):
        """Resolve a pending browser confirmation request."""
        from ..permission_policy import PermissionChoice, normalize_choice_token

        cid = str(confirm_id or "").strip()
        if not cid:
            return False
        with self._lock:
            entry = self._pending_confirms.get(cid)
            if entry is None:
                return False
            parsed = normalize_choice_token(choice) if choice is not None else None
            if parsed is None:
                parsed = PermissionChoice.ALLOW_ONCE if bool(allow) else PermissionChoice.DENY
            allowed = parsed != PermissionChoice.DENY
            entry["allowed"] = allowed
            entry["choice"] = parsed
            self._publish_locked({
                "type": "confirm_resolved",
                "confirm_id": cid,
                "allowed": allowed,
                "choice": parsed.value,
            })
        entry["event"].set()
        return True

    def set_cancel_callback(self, callback):
        with self._lock:
            self._cancel_callback = callback if callable(callback) else None

    def request_cancel(self):
        with self._lock:
            cb = self._cancel_callback
            pending = list(self._pending_confirms.values())
            self._pending_confirms.clear()
        for entry in pending:
            entry["allowed"] = False
            entry["event"].set()
        if cb is None:
            return bool(pending)
        try:
            return bool(cb())
        except Exception:
            return False

    def set_undo_handler(self, handler):
        with self._lock:
            self._undo_handler = handler if callable(handler) else None

    def notify_undo_available(self, entry):
        if not isinstance(entry, dict) or not entry.get("undo_id"):
            return
        with self._lock:
            self._publish_locked({
                "type": "undo_available",
                "undo_id": self._clean(entry.get("undo_id")),
                "action": self._clean(entry.get("action")),
                "path": self._clean(entry.get("path")),
                "label": "Batalkan perubahan terakhir",
            })

    def run_undo(self, undo_id=None):
        with self._lock:
            handler = self._undo_handler
        if handler is None:
            return None
        return handler(undo_id)

    def suspend_call(self, callback, *args, **kwargs):
        return callback(*args, **kwargs)

    def wait_for_enter(self, prompt=None):
        return None

    def close(self):
        with self._lock:
            self._closed = True
            self._streaming = False
            self._cancel_callback = None
            pending = list(self._pending_confirms.values())
            self._pending_confirms.clear()
        for entry in pending:
            entry["allowed"] = False
            entry["event"].set()
