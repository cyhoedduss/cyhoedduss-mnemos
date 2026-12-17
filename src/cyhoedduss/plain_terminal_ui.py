"""Polished plain terminal UI for CYHOEDDUSS conversations."""

import re
import shutil
import sys
import threading
import time


ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")

GOLD = "\033[38;5;220m"
BRONZE = "\033[38;5;172m"
SAGE = "\033[38;5;108m"
IVORY = "\033[38;5;252m"
MUTED = "\033[38;5;244m"
RED = "\033[38;5;167m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"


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

    def begin_activity(self, label="Memikirkan..."):
        if not self.color:
            return
        with self._lock:
            self._activity_label = str(label or "Memproses...")
            self._activity_frame = 0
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
                                f"\r\033[K{MUTED}{frame} {self._activity_label}{RESET}"
                            )
                            sys.stdout.flush()

                t = threading.Thread(
                    target=_tick, daemon=True, name="cyhoedduss-plain-spinner"
                )
                self._activity_thread = t
                t.start()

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
        with self._lock:
            had_label = bool(self._activity_label)
            self._activity_label = ""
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

    def render_header(self):
        width = self._term_width()
        title = self.title
        status_text = f"● {self.status}"
        gap = max(1, width - len(title) - len(status_text))

        if self.color:
            status_color = (
                SAGE if self.status == "ONLINE"
                else GOLD if self.status == "CHECKING"
                else RED
            )
            header_line = (
                f"{BOLD}{GOLD}{title}{RESET}{' ' * gap}{BOLD}{status_color}{status_text}{RESET}"
            )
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
            divider = self._centered_divider("✦ ◈ ✦", dim=False)
            hint = f"{MUTED}Tab: perintah · /clear · /back{RESET}"
        else:
            header_line = f"{title}{' ' * gap}{status_text}"
            model_line = f"Model: {self.model_label}" if self.model_label else ""
            meta_line = (
                f"Vault: {self.vault_status} | Mem: {self.memory_status} | Agent: {self.agent_status}"
            )
            divider = self._centered_divider("✦ ◈ ✦", dim=False)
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
        return f"{IVORY}{plain}{RESET}"

    def write(self, value="", compact=False):
        if value is None:
            return
        raw = str(value)
        if not raw:
            return
        with self._lock:
            self._clear_spinner_line()
            parts = raw.split("\n")
            for idx, part in enumerate(parts):
                plain = ANSI_ESCAPE.sub("", part)
                if idx == 0 and plain.startswith("❯ "):
                    print(self._centered_divider("✦ ◈ ✦", dim=True), flush=True)
                print(self._style_line(part), flush=True)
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
            self._stream_active = True

    def write_stream(self, chunk):
        if not chunk:
            return
        with self._lock:
            if self._activity_label:
                self.stop_activity()
            text = ANSI_ESCAPE.sub("", str(chunk))
            if self.color:
                sys.stdout.write(f"{IVORY}{text}{RESET}")
            else:
                sys.stdout.write(text)
            sys.stdout.flush()

    def finish_stream(self):
        with self._lock:
            self._stream_active = False
            sys.stdout.write(f"{RESET}\n" if self.color else "\n")
            sys.stdout.flush()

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
        prompt = f"\001{BOLD}{GOLD}\002❯ \001{RESET}\002" if self.color else "❯ "

        try:
            while should_continue():
                model_tag = self._active_model_short()
                print(self._centered_divider(model_tag, dim=True), flush=True)
                try:
                    line = self._input_with_completion(prompt)
                except (EOFError, KeyboardInterrupt):
                    break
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
                    on_line(line)
        finally:
            self.stop_activity()
