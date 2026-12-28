"""Polished plain terminal UI for CYHOEDDUSS conversations."""

import re
import shutil
import sys
import threading
import textwrap
import time


ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")

GOLD = "\033[38;5;220m"
BRONZE = "\033[38;5;172m"
SAGE = "\033[38;5;108m"
TEAL = "\033[38;5;73m"
IVORY = "\033[38;5;252m"
MUTED = "\033[38;5;244m"
RED = "\033[38;5;167m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"
HIDE_CURSOR = "\033[?25l"
SHOW_CURSOR = "\033[?25h"
SYNC_START = "\033[?2026h"
SYNC_END = "\033[?2026l"


class PlainTerminalConversationUI:
    """Lightweight terminal interface with Amber Gold theme and Tab completion."""

    SPINNER_FRAMES = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")

    def __init__(
        self,
        status="OFFLINE",
        title="CYHOEDDUSS-MNEMOS",
        suggestions=None,
        vault_status="TERKUNCI",
        memory_status="OFF",
        agent_status="OFF",
        color=None,
        model_label="",
    ):
        self.status = str(status)
        self.title = title
        self.model_label = str(model_label or "")
        self.suggestions = tuple(suggestions or ())
        self.vault_status = str(vault_status)
        self.memory_status = str(memory_status)
        self.agent_status = str(agent_status)
        self.color = sys.stdout.isatty() if color is None else bool(color)
        self._stream_active = False
        self._lock = threading.RLock()
        self._activity_label = ""
        self._activity_frame = 0
        self._activity_stop = None
        self._activity_thread = None
        self._tool_calls_turn = []
        self._tool_calls_last = []
        self._activity_tool_text = ""

    def _status_divider_label(self):
        model = self._active_model_short()
        st = str(self.status or "").strip().lower()
        if model and st in ("online", "offline"):
            return f"{model} · {st}"
        return model or st

    def _render_status_divider(self):
        model = self._active_model_short()
        st = str(self.status or "").strip().lower()
        plain_label = self._status_divider_label() or "✦ ◈ ✦"
        if not self.color or st not in ("online", "offline"):
            return self._centered_divider(plain_label, dim=True)
        width = self._term_width()
        tag = f" {plain_label} "
        if width <= len(tag) + 2:
            st_col = SAGE if st == "online" else RED
            if model:
                return f"{DIM}{BRONZE}{model} · {RESET}{st_col}{st}{RESET}"
            return f"{st_col}{st}{RESET}"
        left = (width - len(tag)) // 2
        right = width - len(tag) - left
        st_col = SAGE if st == "online" else RED
        if model:
            inner = f" {DIM}{BRONZE}{model} · {RESET}{st_col}{st}{RESET} "
        else:
            inner = f" {st_col}{st}{RESET} "
        return f"{DIM}{BRONZE}{'─' * left}{RESET}{inner}{DIM}{BRONZE}{'─' * right}{RESET}"

    def set_status(self, status):
        self.status = str(status)

    def set_vault_status(self, status):
        self.vault_status = str(status)

    def set_memory_status(self, status):
        self.memory_status = str(status)

    def set_agent_status(self, status):
        self.agent_status = str(status)

    def set_model(self, provider=None, model=None):
        parts = [str(p).strip() for p in (provider, model) if p and str(p).strip()]
        self.model_label = " · ".join(parts)

    def _term_width(self):
        return max(
            24,
            min(shutil.get_terminal_size(fallback=(64, 24)).columns, 64),
        )

    def _active_model_short(self):
        raw = str(self.model_label or "").strip()
        if not raw:
            return ""
        if " · " in raw:
            return raw.split(" · ")[-1].strip()
        return raw

    def _centered_divider(self, label="", *, dim=False):
        width = self._term_width()
        if not label:
            line = "─" * width
        else:
            tag = f" {label} "
            if width <= len(tag) + 2:
                line = tag.strip()[:width]
            else:
                left = (width - len(tag)) // 2
                right = width - len(tag) - left
                line = ("─" * left) + tag + ("─" * right)
        if not self.color:
            return line
        prefix = f"{DIM}{BRONZE}" if dim else BRONZE
        return f"{prefix}{line}{RESET}"

    def _clear_spinner_line(self):
        if self._activity_label and self.color:
            sys.stdout.write("\r\033[K")
            sys.stdout.flush()

    def _truncate_text(self, text, max_len):
        if max_len <= 0:
            return ""
        if len(text) <= max_len:
            return text
        if max_len <= 3:
            return text[:max_len]
        return text[: max_len - 3] + "..."

    def _format_activity_line_locked(self, frame):
        # Margin aman 2 kolom agar spinner tidak auto-wrap di layar sempit
        # (karakter ⚙ pada sebagian font mobile bisa memakan >1 kolom).
        max_cols = max(16, shutil.get_terminal_size(fallback=(64, 24)).columns - 2)
        prefix_len = len(f"{frame} ")
        label = self._activity_label
        tool_text = self._activity_tool_text

        if tool_text:
            sep = " │ "
            full_len = prefix_len + len(label) + len(sep) + len(tool_text)
            if full_len > max_cols and " (Ctrl+C: stop)" in label:
                label = label.replace(" (Ctrl+C: stop)", "").strip()
                full_len = prefix_len + len(label) + len(sep) + len(tool_text)
            if full_len > max_cols:
                avail_for_tool = max_cols - prefix_len - len(label) - len(sep)
                if avail_for_tool >= 12:
                    tool_text = self._truncate_text(tool_text, avail_for_tool)
                else:
                    short_label = self._truncate_text(
                        label, max(8, (max_cols - prefix_len - len(sep)) // 2)
                    )
                    avail_for_tool = max_cols - prefix_len - len(short_label) - len(sep)
                    if avail_for_tool >= 8:
                        label = short_label
                        tool_text = self._truncate_text(tool_text, avail_for_tool)
                    else:
                        label = self._truncate_text(label, max_cols - prefix_len)
                        tool_text = ""
        else:
            label = self._truncate_text(label, max_cols - prefix_len)

        base = f"{BRONZE}{frame} {label}{RESET}"
        if tool_text:
            return f"{base} {DIM}{MUTED}│{RESET} {TEAL}{tool_text}{RESET}"
        return base

    def begin_activity(self, label="Agent berpikir..."):
        with self._lock:
            self._tool_calls_turn = []
            self._activity_tool_text = ""
        if not self.color:
            return
        with self._lock:
            self._activity_label = str(label or "Agent berpikir...")
            self._activity_frame = 0
            first_frame = self.SPINNER_FRAMES[0]
            sys.stdout.write(f"\r\033[K{self._format_activity_line_locked(first_frame)}")
            sys.stdout.flush()
            self._activity_frame = 1
            if self._activity_thread is None or not self._activity_thread.is_alive():
                stop_ev = threading.Event()
                self._activity_stop = stop_ev

                def _tick():
                    while not stop_ev.wait(0.1):
                        with self._lock:
                            if not self._activity_label:
                                break
                            frame = self.SPINNER_FRAMES[
                                self._activity_frame % len(self.SPINNER_FRAMES)
                            ]
                            self._activity_frame = (self._activity_frame + 1) % len(
                                self.SPINNER_FRAMES
                            )
                            sys.stdout.write(
                                f"\r\033[K{self._format_activity_line_locked(frame)}"
                            )
                            sys.stdout.flush()

                t = threading.Thread(
                    target=_tick, daemon=True, name="cyhoedduss-plain-spinner"
                )
                self._activity_thread = t
                t.start()

    def record_tool_call(self, name, detail="", ts=""):
        tool_name = str(name or "").strip()
        if not tool_name:
            return
        with self._lock:
            self._tool_calls_turn.append({
                "time": str(ts or ""),
                "tool": tool_name,
                "detail": str(detail or ""),
            })
            count = len(self._tool_calls_turn)
            short_name = tool_name if len(tool_name) <= 28 else tool_name[:25] + "..."
        tool_badge = f"⚙ tool #{count}: {short_name}"
        if self.color:
            with self._lock:
                self._activity_tool_text = tool_badge
                if not self._activity_label:
                    self.begin_activity("Agent berpikir...")
                    self._activity_tool_text = tool_badge
                frame = self.SPINNER_FRAMES[
                    self._activity_frame % len(self.SPINNER_FRAMES)
                ]
                sys.stdout.write(f"\r\033[K{self._format_activity_line_locked(frame)}")
                sys.stdout.flush()

    def update_activity(self, label):
        if not self.color:
            return
        with self._lock:
            if not self._activity_label:
                self.begin_activity(label)
                return
            self._activity_label = str(label or self._activity_label)

    def stop_activity(self):
        thread = None
        completed_tools = 0
        with self._lock:
            had_label = bool(self._activity_label)
            self._activity_label = ""
            self._activity_tool_text = ""
            if self._tool_calls_turn:
                completed_tools = len(self._tool_calls_turn)
                self._tool_calls_last = list(self._tool_calls_turn)
                self._tool_calls_turn = []
            if self._activity_stop is not None:
                self._activity_stop.set()
            thread = self._activity_thread
            self._activity_thread = None
            self._activity_stop = None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=0.2)
        if had_label and self.color:
            sys.stdout.write("\r\033[K")
            sys.stdout.flush()
        if completed_tools > 0:
            summary = (
                f"[CYHOEDDUSS] ── Selesai: {completed_tools} tool berhasil "
                "dieksekusi (Ketik /details untuk melihat riwayat) ──"
            )
            if self.color:
                sys.stdout.write(f"{DIM}{SAGE}{summary}{RESET}\n")
            else:
                sys.stdout.write(f"{summary}\n")
            sys.stdout.flush()

    def render_header(self):
        self._header_shown = True
        title = self.title
        divider = self._render_status_divider()

        if self.color:
            header_line = f"{BOLD}{GOLD}{title}{RESET}"
            model_line = (
                f"{BRONZE}Model: {self.model_label}{RESET}"
                if self.model_label
                else f"{BRONZE}Intelligent & Secure AI Provider Gateway{RESET}"
            )
            v_col = SAGE if self.vault_status == "TERBUKA" else RED
            m_col = SAGE if self.memory_status == "ON" else RED
            a_col = SAGE if self.agent_status == "ON" else RED
            meta_line = (
                f"{BRONZE}Vault: {RESET}{v_col}{self.vault_status}{RESET}"
                f"{BRONZE} | Mem: {RESET}{m_col}{self.memory_status}{RESET}"
                f"{BRONZE} | Agent: {RESET}{a_col}{self.agent_status}{RESET}"
            )
            hint = f"{MUTED}Tab: perintah · /clear · /back{RESET}"
        else:
            header_line = title
            model_line = f"Model: {self.model_label}" if self.model_label else ""
            meta_line = (
                f"Vault: {self.vault_status} | Mem: {self.memory_status} | Agent: {self.agent_status}"
            )
            hint = "Tab: perintah · /clear · /back"

        print(header_line, flush=True)
        if model_line:
            print(model_line, flush=True)
        print(meta_line, flush=True)
        print(divider, flush=True)
        print(hint, flush=True)

    def _style_line(self, raw_line):
        plain = ANSI_ESCAPE.sub("", raw_line)
        if not self.color or not plain:
            return raw_line
        if plain.startswith("❯ "):
            return f"{BOLD}{GOLD}{plain}{RESET}"
        if plain.startswith("▎ "):
            return f"{BOLD}{SAGE}{plain}{RESET}"
        if plain.startswith(("⚙", "Waktu respons:", "Token:")):
            return f"{MUTED}{plain}{RESET}"
        if plain.startswith("── ") or plain.startswith("───"):
            return f"{DIM}{BRONZE}{plain}{RESET}"
        if plain.startswith("Percakapan dimulai."):
            return f"{MUTED}{plain}{RESET}"
        if plain.lstrip().startswith(("⚠ Konfirmasi tool", "Alasan:")):
            return f"\033[1;38;2;255;85;85m{plain}{RESET}"
        stripped = plain.lstrip()
        indent = plain[:len(plain) - len(stripped)]
        if (stripped.startswith("[") and stripped.endswith("]")) or (
            stripped.endswith(":")
            and len(stripped) <= 48
            and not stripped.startswith(("http", "❯", "▎"))
        ) or stripped.startswith(("Folder kerja storage:", "Sumber")):
            return f"{indent}{BOLD}{GOLD}{stripped}{RESET}"
        m_kv = re.match(r"^(\s*)([A-Za-z][A-Za-z0-9 /_()-]{1,28})(\s*:\s*)(.+)$", plain)
        if m_kv and not stripped.startswith("http"):
            lead, key, sep, val = m_kv.groups()
            val_upper = val.strip().upper().lstrip("● ").strip()
            if val_upper in ("ONLINE", "UNLOCKED", "TERBUKA", "ACTIVE", "ON", "TERSEDIA", "AKTIF"):
                val_styled = f"{BOLD}{SAGE}{val}{RESET}"
            elif val_upper in ("OFFLINE", "LOCKED", "TERKUNCI", "OFF", "INACTIVE", "TIDAK TERSEDIA", "NONAKTIF"):
                val_styled = f"{BOLD}{RED}{val}{RESET}"
            elif val_upper in ("CHECKING", "DIPERLUKAN"):
                val_styled = f"{BOLD}{GOLD}{val}{RESET}"
            else:
                val_styled = f"{IVORY}{self._colorize_badges(val)}{RESET}"
            return f"{lead}{GOLD}{key}{RESET}{MUTED}{sep}{RESET}{val_styled}"
        m_bracket = re.match(r"^(\s*)(\[\d+\])(\s+)(.*)$", plain)
        if m_bracket:
            lead, num, sp, rest = m_bracket.groups()
            rest = rest.replace("[bawaan]", f"{BRONZE}[bawaan]{IVORY}")
            rest = self._colorize_badges(rest)
            return f"{lead}{BOLD}{GOLD}{num}{RESET}{sp}{IVORY}{rest}{RESET}"
        m_num = re.match(r"^(\s*)(\d+\.)(\s+)(.*)$", plain)
        if m_num:
            lead, num, sp, rest = m_num.groups()
            return f"{lead}{BOLD}{GOLD}{num}{RESET}{sp}{IVORY}{self._colorize_badges(rest)}{RESET}"
        return f"{IVORY}{self._colorize_badges(plain)}{RESET}"

    def _colorize_badges(self, text: str) -> str:
        if not self.color or not text:
            return text
        badge_colors = {
            "[utama]": f"{BOLD}{SAGE}",
            "[terverifikasi]": f"{BOLD}{SAGE}",
            "[baru]": f"{BOLD}{GOLD}",
            "[chat saja]": f"{BOLD}{BRONZE}",
            "[gagal]": f"{BOLD}{RED}",
        }
        out = text
        for token, color in badge_colors.items():
            if token in out:
                out = out.replace(token, f"{color}{token}{RESET}{IVORY}")
        return out

    @staticmethod
    def _wrap_hanging_plain(plain: str, width: int) -> list[str]:
        if not plain or len(plain) <= width:
            return [plain]
        stripped = plain.lstrip()
        if stripped.startswith(("http://", "https://", "❯ ", "▎ ")):
            return [plain]
        m_kv = re.match(r"^(\s*[A-Za-z][A-Za-z0-9 /_()-]{1,28}\s*:\s*)(.+)$", plain)
        if m_kv and not stripped.startswith("http"):
            prefix, body = m_kv.groups()
            sub_indent = " " * len(prefix)
            if len(sub_indent) < width - 12:
                return textwrap.wrap(
                    body,
                    width=width,
                    initial_indent=prefix,
                    subsequent_indent=sub_indent,
                    break_long_words=False,
                    break_on_hyphens=False,
                ) or [plain]
        m_list = re.match(r"^(\s*(?:\[\d+\]|\d+\.)\s+)(.+)$", plain)
        if m_list:
            prefix, body = m_list.groups()
            sub_indent = " " * len(prefix)
            if len(sub_indent) < width - 12:
                return textwrap.wrap(
                    body,
                    width=width,
                    initial_indent=prefix,
                    subsequent_indent=sub_indent,
                    break_long_words=False,
                    break_on_hyphens=False,
                ) or [plain]
        return textwrap.wrap(
            plain,
            width=max(20, width),
            break_long_words=False,
            break_on_hyphens=False,
        ) or [plain]

    def write(self, value="", compact=False):
        if value is None:
            return
        raw = str(value)
        if not raw:
            return
        self.stop_activity()
        with self._lock:
            parts = raw.split("\n")
            term_w = max(32, shutil.get_terminal_size(fallback=(64, 24)).columns - 1)
            for idx, part in enumerate(parts):
                plain = ANSI_ESCAPE.sub("", part)
                if idx == 0 and plain.startswith("❯ "):
                    print(self._centered_divider("✦ ◈ ✦", dim=True), flush=True)
                wrapped = self._wrap_hanging_plain(plain, term_w)
                is_alert = plain.lstrip().startswith(("⚠ Konfirmasi tool", "Alasan:"))
                if len(wrapped) == 1:
                    print(self._style_line(part), flush=True)
                else:
                    print(self._style_line(wrapped[0]), flush=True)
                    for cont in wrapped[1:]:
                        cont_color = "\033[1;38;2;255;85;85m" if is_alert else IVORY
                        print(f"{cont_color}{cont}{RESET}" if self.color else cont, flush=True)
            self._stream_active = False

    def begin_stream(self, prefix=""):
        with self._lock:
            self.stop_activity()
            raw_prefix = ANSI_ESCAPE.sub("", str(prefix or "")).strip()
            if prefix:
                if self.color and raw_prefix:
                    label = raw_prefix.rstrip(">").strip()
                    if label.startswith("▎ "):
                        label = label[2:].strip()
                    sys.stdout.write(f"\n{BOLD}{SAGE}▎ {label}{RESET}\n")
                else:
                    sys.stdout.write(str(prefix))
                sys.stdout.flush()
            self._reset_stream_style_state_locked()
            self._stream_active = True

    @staticmethod
    def _stream_ease_out_step(remaining: int) -> int:
        if remaining > 80:
            return max(1, (remaining + 7) // 8)
        if remaining >= 31:
            return 4
        if remaining >= 13:
            return 2
        return 1

    def _clear_stream_cursor_locked(self):
        if getattr(self, "_cursor_shown", False):
            sys.stdout.write("\033[1D\033[K")
            self._cursor_shown = False

    def _reset_stream_style_state_locked(self):
        self._stream_line_buf = ""
        self._stream_col = 0
        self._stream_word_buf = ""
        self._stream_term_w = max(24, shutil.get_terminal_size(fallback=(64, 24)).columns - 2)
        self._in_bold = False
        self._in_code = False
        self._in_num_prefix = False
        self._pending_star = False
        self._line_is_heading = False
        self._at_line_start = True

    @staticmethod
    def _visible_stream_len(word: str) -> int:
        if "\033" not in word:
            return len(word)
        return len(re.sub(r"\033\[[0-9;]*m", "", word))

    def _wrap_stream_chunk_locked(self, text: str, *, flush: bool = False) -> str:
        """Buffer partial words so streamed lines wrap on word boundaries."""
        if not text and not flush:
            return ""
        term_w = getattr(self, "_stream_term_w", None)
        if term_w is None:
            term_w = max(24, shutil.get_terminal_size(fallback=(64, 24)).columns - 2)
            self._stream_term_w = term_w
        col = getattr(self, "_stream_col", 0)
        word = getattr(self, "_stream_word_buf", "")
        out = []

        def _flush_word():
            nonlocal col, word
            if not word:
                return
            wlen = self._visible_stream_len(word)
            if col > 0 and col + wlen > term_w:
                out.append("\n")
                col = 0
            out.append(word)
            col += wlen
            word = ""

        for ch in text:
            if ch == "\n":
                _flush_word()
                out.append("\n")
                col = 0
            elif ch in (" ", "\t"):
                _flush_word()
                step = 4 if ch == "\t" else 1
                if col > 0 and col + step > term_w:
                    out.append("\n")
                    col = 0
                else:
                    out.append(ch)
                    col += step
            else:
                word += ch
                if self._visible_stream_len(word) >= term_w:
                    _flush_word()

        if flush:
            _flush_word()

        self._stream_col = col
        self._stream_word_buf = word
        return "".join(out)

    def _write_stream_raw_locked(self, text: str, *, flush_word: bool = False):
        wrapped_text = self._wrap_stream_chunk_locked(text or "", flush=flush_word)
        if not wrapped_text:
            return
        text = wrapped_text
        self._clear_stream_cursor_locked()
        show_cursor = bool(self.color and getattr(sys.stdout, "isatty", lambda: False)())
        if not self.color:
            sys.stdout.write(text)
            sys.stdout.flush()
            return

        if not hasattr(self, "_at_line_start"):
            self._reset_stream_style_state_locked()

        if getattr(self, "_pending_star", False):
            self._pending_star = False
            text = "*" + text

        out = []
        active_code = ""

        def _emit(code: str, s: str):
            nonlocal active_code
            if not s:
                return
            if code != active_code:
                out.append(code if code else RESET)
                active_code = code
            out.append(s)

        i = 0
        n = len(text)
        while i < n:
            ch = text[i]
            if ch == "\n":
                self._in_bold = False
                self._in_code = False
                self._in_num_prefix = False
                self._line_is_heading = False
                self._at_line_start = True
                if active_code:
                    out.append(RESET)
                    active_code = ""
                out.append("\n")
                i += 1
                continue

            if self._at_line_start:
                if ch == " " and not self._in_num_prefix:
                    out.append(ch)
                    i += 1
                    continue
                if ch.isdigit():
                    self._in_num_prefix = True
                    _emit(f"{BOLD}{GOLD}", ch)
                    i += 1
                    continue
                if self._in_num_prefix and ch == ".":
                    self._in_num_prefix = False
                    self._at_line_start = False
                    _emit(f"{BOLD}{GOLD}", ".")
                    out.append(RESET)
                    active_code = ""
                    i += 1
                    continue
                if self._in_num_prefix:
                    self._in_num_prefix = False
                    self._at_line_start = False
                else:
                    if ch == "#":
                        self._line_is_heading = True
                        self._at_line_start = False
                        _emit(f"{BOLD}{GOLD}", ch)
                        i += 1
                        continue
                    if ch in ("-", "*", "•") and (i + 1 >= n or text[i + 1] == " "):
                        self._at_line_start = False
                        _emit(f"{BOLD}{GOLD}", ch)
                        out.append(RESET)
                        active_code = ""
                        i += 1
                        continue
                    if text[i:].startswith("---"):
                        self._at_line_start = False
                        _emit(BRONZE, "---")
                        out.append(RESET)
                        active_code = ""
                        i += 3
                        continue
                    self._at_line_start = False

            if self._line_is_heading:
                _emit(f"{BOLD}{GOLD}", ch)
                i += 1
                continue

            if ch == "*" and i + 1 == n:
                self._pending_star = True
                i += 1
                continue

            if ch == "*" and i + 1 < n and text[i + 1] == "*":
                self._in_bold = not self._in_bold
                _emit(f"{BOLD}{GOLD}", "**")
                if not self._in_bold:
                    out.append(RESET)
                    active_code = ""
                i += 2
                continue

            if ch == "`":
                self._in_code = not self._in_code
                _emit(SAGE, "`")
                if not self._in_code:
                    out.append(RESET)
                    active_code = ""
                i += 1
                continue

            if self._in_bold:
                _emit(f"{BOLD}{GOLD}", ch)
            elif self._in_code:
                _emit(SAGE, ch)
            else:
                _emit(IVORY, ch)
            i += 1

        if active_code:
            out.append(RESET)
        sys.stdout.write("".join(out))
        if show_cursor and not text.endswith("\n"):
            sys.stdout.write(f"{BOLD}{GOLD}▌{RESET}")
            self._cursor_shown = True
        sys.stdout.flush()

    def write_stream(self, chunk):
        if not chunk:
            return
        text = ANSI_ESCAPE.sub("", str(chunk))
        if not text:
            return
        with self._lock:
            if self._activity_label:
                self.stop_activity()
            if not getattr(sys.stdout, "isatty", lambda: False)():
                self._write_stream_raw_locked(text, flush_word=True)
                return
            if self.color and not getattr(self, "_stream_cursor_hidden", False):
                sys.stdout.write(HIDE_CURSOR)
                self._stream_cursor_hidden = True
            pending = getattr(self, "_stream_pending_line", "") + text
            prev_blank = getattr(self, "_stream_prev_blank", True)
            while "\n" in pending:
                line_part, pending = pending.split("\n", 1)
                t0 = time.monotonic()
                if self.color:
                    sys.stdout.write(SYNC_START)
                self._write_stream_raw_locked(line_part + "\n")
                if self.color:
                    sys.stdout.write(SYNC_END)
                sys.stdout.flush()
                is_blank = not line_part.strip()
                if is_blank:
                    delay = 0.0 if prev_blank else 0.15
                else:
                    delay = 0.028
                prev_blank = is_blank
                rem = delay - (time.monotonic() - t0)
                if rem > 0:
                    time.sleep(rem)
            self._stream_prev_blank = prev_blank
            self._stream_pending_line = pending

    def finish_stream(self):
        with self._lock:
            pending = getattr(self, "_stream_pending_line", "")
            if pending or getattr(self, "_stream_word_buf", ""):
                self._stream_pending_line = ""
                if self.color:
                    sys.stdout.write(SYNC_START)
                self._write_stream_raw_locked(pending, flush_word=True)
                if self.color:
                    sys.stdout.write(SYNC_END)
            self._stream_prev_blank = True
            self._clear_stream_cursor_locked()
            if getattr(self, "_pending_star", False):
                self._pending_star = False
                sys.stdout.write(f"{IVORY}*{RESET}" if self.color else "*")
            self._reset_stream_style_state_locked()
            self._stream_active = False
            if getattr(self, "_stream_cursor_hidden", False):
                sys.stdout.write(SHOW_CURSOR)
                self._stream_cursor_hidden = False
            sys.stdout.write(f"{RESET}\n" if self.color else "\n")
            sys.stdout.flush()

    def stream_text_smooth(self, text, prefix="", delay_sec=0.045):
        """Stream completed text line-by-line (105ms) with pure forward-append styling."""
        del delay_sec
        raw = str(text or "")
        if raw:
            term_w = max(24, shutil.get_terminal_size(fallback=(64, 24)).columns - 2)
            wrapped_lines = []
            for ln in raw.split("\n"):
                stripped = ln.strip()
                if not ln or stripped.startswith(("```", "http://", "https://")):
                    wrapped_lines.append(ln)
                else:
                    wrapped_lines.extend(
                        textwrap.wrap(
                            ln,
                            width=term_w,
                            break_long_words=False,
                            break_on_hyphens=False,
                            replace_whitespace=False,
                        ) or [ln]
                    )
            raw = "\n".join(wrapped_lines)
        self.begin_stream(prefix)
        try:
            if raw:
                self.write_stream(raw)
        finally:
            self.finish_stream()

    def suspend_call(self, callback, *args, **kwargs):
        self.stop_activity()
        return callback(*args, **kwargs)

    def wait_for_enter(self, prompt="Tekan Enter untuk kembali ke percakapan..."):
        try:
            input(prompt)
        except (EOFError, KeyboardInterrupt):
            pass

    def _filtered_suggestions(self, value):
        if not value.startswith("/"):
            return []

        prefix = value.casefold()
        return [
            item for item in self.suggestions
            if item.casefold().startswith(prefix)
        ]

    def _input_with_completion(self, prompt):
        try:
            import readline
        except ImportError:
            return input(prompt)

        previous_completer = readline.get_completer()
        previous_delimiters = readline.get_completer_delims()
        has_display_hook = hasattr(readline, "set_completion_display_matches_hook")

        def complete(text, state):
            matches = self._filtered_suggestions(text)
            if state < len(matches):
                return matches[state]
            return None

        def display_matches(_substitution, matches, _longest):
            if not matches:
                return
            try:
                from .terminal_ui import CursesConversationUI
                descriptions = dict(CursesConversationUI.COMMAND_DESCRIPTIONS)
            except Exception:
                descriptions = {}
            descriptions.setdefault("/clear", "Bersihkan layar & tampilkan header")

            width = self._term_width()
            col_w = min(26, max(len(m) for m in matches) + 2)
            sys.stdout.write("\n")
            for item in matches[:12]:
                desc = descriptions.get(item, "")
                left = item.ljust(col_w)[:col_w]
                avail = max(0, width - col_w - 3)
                desc_part = f"│ {desc[:avail]}" if desc and avail > 0 else ""
                if self.color:
                    sys.stdout.write(
                        f"  {BOLD}{GOLD}{left}{RESET}{IVORY}{desc_part}{RESET}\n"
                    )
                else:
                    sys.stdout.write(f"  {left}{desc_part}\n")
            if len(matches) > 12:
                extra = f"  ... (+{len(matches) - 12} perintah lainnya)"
                sys.stdout.write(f"{MUTED}{extra}{RESET}\n" if self.color else f"{extra}\n")
            buf = readline.get_line_buffer() if hasattr(readline, "get_line_buffer") else ""
            sys.stdout.write(f"{prompt}{buf}")
            sys.stdout.flush()

        try:
            # Perlakukan seluruh perintah, termasuk spasi, sebagai satu input.
            readline.set_completer_delims("\t\n")
            readline.set_completer(complete)
            if has_display_hook:
                readline.set_completion_display_matches_hook(display_matches)
            readline.parse_and_bind("tab: complete")
            return input(prompt)
        finally:
            if has_display_hook:
                readline.set_completion_display_matches_hook(None)
            readline.set_completer(previous_completer)
            readline.set_completer_delims(previous_delimiters)

    def run(self, on_line, should_continue=lambda: True):
        prompt = f"\001{BOLD}{GOLD}\002❯ " if self.color else "❯ "

        try:
            while should_continue():
                print(self._render_status_divider(), flush=True)
                try:
                    line = self._input_with_completion(prompt)
                except (EOFError, KeyboardInterrupt):
                    break
                finally:
                    if self.color:
                        sys.stdout.write(RESET)
                        sys.stdout.flush()
                stripped = line.strip().lower()

                if stripped in ("/back", "/menu"):
                    break

                if stripped == "/clear":
                    if self.color:
                        sys.stdout.write("\033[2J\033[H")
                        sys.stdout.flush()
                    self.render_header()
                    continue

                if line.strip():
                    try:
                        on_line(line)
                    except KeyboardInterrupt:
                        self.stop_activity()
                        self.write("[Dihentikan] Proses menjawab dibatalkan.", compact=True)
        finally:
            self.stop_activity()
