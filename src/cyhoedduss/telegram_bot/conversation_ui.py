"""Telegram conversation adapter for CYHOEDDUSS."""

import html
import re
import threading


_ANSI_PATTERN = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
TELEGRAM_MESSAGE_LIMIT = 4000

_CODE_BLOCK_RE = re.compile(r"```(?:[A-Za-z0-9_+-]+)?\n?(.*?)```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)
_STRIKE_RE = re.compile(r"~~(.+?)~~")
_ITALIC_RE = re.compile(r"(?<!\*)\*(?!\s)([^*\n]+?)(?<!\s)\*(?!\*)")
_KNOWN_PROVIDER_PREFIX_RE = re.compile(
    r"^(?:gemini|groq|openrouter|cloudflare|zai|deepseek_web|deepseek|local|solus|agent|cyhoedduss)\s*>\s*\n?",
    re.IGNORECASE,
)
_KNOWN_PROVIDER_PROMPT_RE = re.compile(
    r"^(?:gemini|groq|openrouter|cloudflare|zai|deepseek_web|deepseek|local|solus|agent|cyhoedduss)\s*>\s*$",
    re.IGNORECASE,
)
_HEADING_RE = re.compile(r"^#{1,6}\s+(.+)$", re.MULTILINE)
_BULLET_RE = re.compile(r"^([ \t]*)[*-]\s+", re.MULTILINE)


def markdown_to_telegram_html(text):
    """Convert common Markdown syntax into safe Telegram HTML."""
    value = str(text or "").replace("\x00", "")
    if not value:
        return ""

    placeholders = []

    def _stash(replacement):
        token = f"\x00PH{len(placeholders)}\x00"
        placeholders.append(replacement)
        return token

    value = _CODE_BLOCK_RE.sub(
        lambda m: _stash(
            f"<pre><code>{html.escape(m.group(1).rstrip(chr(10)), quote=False)}</code></pre>"
        ),
        value,
    )
    value = _INLINE_CODE_RE.sub(
        lambda m: _stash(f"<code>{html.escape(m.group(1), quote=False)}</code>"),
        value,
    )
    value = _LINK_RE.sub(
        lambda m: _stash(
            f'<a href="{html.escape(m.group(2), quote=True)}">'
            f"{html.escape(m.group(1), quote=False)}</a>"
        ),
        value,
    )

    value = html.escape(value, quote=False)
    value = _HEADING_RE.sub(r"<b>\1</b>", value)
    value = _BULLET_RE.sub(r"\1• ", value)
    value = _BOLD_RE.sub(lambda m: f"<b>{m.group(1)}</b>", value)
    value = _STRIKE_RE.sub(r"<s>\1</s>", value)
    value = _ITALIC_RE.sub(r"<i>\1</i>", value)

    for idx in range(len(placeholders) - 1, -1, -1):
        value = value.replace(f"\x00PH{idx}\x00", placeholders[idx])

    return value


def split_telegram_message(text, limit=TELEGRAM_MESSAGE_LIMIT):
    """Split text into chunks safely below Telegram's 4096-char limit."""
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ValueError("limit must be a positive integer.")

    value = str(text or "").strip()
    if not value:
        return []

    def _update_open_fence(chunk_text, current_fence):
        fence = current_fence
        for line in chunk_text.splitlines():
            stripped = line.lstrip()
            if stripped.startswith("```"):
                if fence is None:
                    fence = stripped.strip()
                else:
                    fence = None
        return fence

    chunks = []
    remaining = value
    open_fence = None

    while len(remaining) > limit:
        prefix = f"{open_fence}\n" if open_fence else ""
        reserve_close = 4
        eff_limit = max(1, limit - len(prefix) - reserve_close)
        window = remaining[:eff_limit]
        split_at = window.rfind("\n\n")
        if split_at < eff_limit // 3:
            split_at = window.rfind("\n")
        if split_at < eff_limit // 3:
            split_at = window.rfind(" ")
        if split_at < eff_limit // 3:
            split_at = eff_limit

        raw_part = remaining[:split_at].rstrip()
        remaining = remaining[split_at:].lstrip("\n")
        if not raw_part:
            continue
        candidate = f"{prefix}{raw_part}"
        next_fence = _update_open_fence(raw_part, open_fence)
        if next_fence is not None and remaining:
            candidate = f"{candidate}\n```"
        chunks.append(candidate)
        open_fence = next_fence

    if remaining:
        prefix = f"{open_fence}\n" if open_fence else ""
        chunks.append(f"{prefix}{remaining}")

    return chunks


class TelegramConversationUI:
    """Thread-safe output buffer adapter for Telegram Bot turns."""

    is_remote = True

    _INTERNAL_PREFIXES = (
        "Percakapan Telegram Bot dimulai.",
        "Vault terkunci;",
        "Migrasi HISTORY diperlukan;",
        "Waktu respons:",
    )

    def __init__(self):
        self._lock = threading.Lock()
        self._messages = []
        self._stream_chunks = []
        self._streaming = False
        self._closed = False
        self._activity_label = ""
        self._confirm_handler = None

    @staticmethod
    def _clean(value):
        return _ANSI_PATTERN.sub("", str(value))

    def write(self, value="", compact=False, internal=False):
        del compact
        if internal or value is None or not str(value):
            return

        cleaned = self._clean(value)
        stripped = cleaned.lstrip()
        if stripped.startswith(self._INTERNAL_PREFIXES):
            return
        if _KNOWN_PROVIDER_PROMPT_RE.fullmatch(stripped):
            return

        with self._lock:
            if not self._closed:
                cleaned = _KNOWN_PROVIDER_PREFIX_RE.sub("", cleaned)
                cleaned = re.sub(r"\[File aktif di storage:[^\]]+\]\s*", "", cleaned)
                if cleaned.strip():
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

    def peek_stream(self):
        """Return current streamed text without clearing the buffer."""
        with self._lock:
            if not self._stream_chunks:
                return ""
            return "".join(self._stream_chunks).strip()

    def finish_stream(self):
        with self._lock:
            if self._closed or not self._streaming:
                return
            combined = "".join(self._stream_chunks).strip()
            self._stream_chunks = []
            self._streaming = False
            if combined:
                self._messages.append(combined)

    def begin_activity(self, label=""):
        with self._lock:
            self._activity_label = (
                self._clean(label).replace("(Ctrl+C: stop)", "").strip()
            )

    def update_activity(self, label=""):
        with self._lock:
            self._activity_label = (
                self._clean(label).replace("(Ctrl+C: stop)", "").strip()
            )

    def stop_activity(self):
        with self._lock:
            self._activity_label = ""

    def peek_activity(self):
        with self._lock:
            return self._activity_label

    def notify_undo_available(self, entry):
        self._undo_id = str(entry.get("undo_id") or "")

    def take_undo_id(self):
        undo_id, self._undo_id = getattr(self, "_undo_id", ""), ""
        return undo_id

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

    def set_confirm_handler(self, handler):
        with self._lock:
            self._confirm_handler = handler if callable(handler) else None

    def confirm(self, tool_name, preview="", arguments=None, timeout=60.0, choices=None, reason=""):
        """Request tool confirmation via Telegram inline buttons; auto-deny if unset."""
        del arguments
        from ..permission_policy import PermissionChoice, choice_label_id

        with self._lock:
            handler = self._confirm_handler
        if handler is None:
            self.write(
                f"⚠ Konfirmasi tool '{self._clean(tool_name)}' ditolak otomatis "
                "(handler tombol Telegram belum aktif)."
            )
            return PermissionChoice.DENY if choices is not None else False
        clean_name = self._clean(tool_name)
        clean_prev = self._clean(preview or "")
        try:
            if choices is not None:
                try:
                    answer = handler(clean_name, clean_prev, timeout=timeout, choices=choices, reason=reason)
                except TypeError:
                    answer = handler(clean_name, clean_prev, timeout=timeout)
            else:
                answer = handler(clean_name, clean_prev, timeout=timeout)
        except Exception:
            self.write(f"❌ Konfirmasi '{clean_name}': Ditolak (error)")
            return PermissionChoice.DENY if choices is not None else False
        if answer is None:
            self.write(f"⏱ Konfirmasi '{clean_name}': Kedaluwarsa (ditolak otomatis)")
            return None
        if isinstance(answer, PermissionChoice):
            allowed = answer != PermissionChoice.DENY and answer != PermissionChoice.TIMEOUT_DENY
            icon = "✅" if allowed else "❌"
            self.write(f"{icon} Konfirmasi '{clean_name}': {choice_label_id(answer)}")
            return answer if choices is not None else allowed
        allowed = bool(answer)
        self.write(
            f"✅ Konfirmasi '{clean_name}': Diizinkan"
            if allowed
            else f"❌ Konfirmasi '{clean_name}': Ditolak"
        )
        if choices is not None:
            return PermissionChoice.ALLOW_ONCE if allowed else PermissionChoice.DENY
        return allowed

    def suspend_call(self, fn, *args, **kwargs):
        return fn(*args, **kwargs)

    def close(self):
        with self._lock:
            self._closed = True
            self._streaming = False
            self._stream_chunks.clear()
            self._messages.clear()
