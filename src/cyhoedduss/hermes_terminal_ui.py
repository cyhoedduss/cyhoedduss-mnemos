"""Hermes-style Classic CLI for CYHOEDDUSS-MNEMOS.

Adapts Hermes Agent's Classic CLI architecture (persistent ``prompt_toolkit``
``Application`` + ``HSplit`` + ``patch_stdout`` + thread-safe ``run_in_terminal``
scrollback printing + live ``spinner_widget`` + pinned ``status_bar`` + bronze
horizontal composer rules + boxed line-buffered streaming ``╭─ ... ─╮`` / ``╰───╯``)
while preserving the authentic CYHOEDDUSS bright gold palette, italic plain-text
``thinking`` shimmer (zero emojis/spinner glyphs), and full Indonesian slash-command
descriptions.
"""

from __future__ import annotations

import asyncio
from collections import deque
import inspect
import re
import shutil
import sys
import textwrap
import threading
import time
from typing import Callable, Iterable

from prompt_toolkit import print_formatted_text
from prompt_toolkit.application import Application, get_app_or_none, run_in_terminal
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import ANSI
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import (
    ConditionalContainer,
    Dimension,
    FormattedTextControl,
    HSplit,
    Layout,
    Window,
)
from prompt_toolkit.layout.menus import CompletionsMenu
from prompt_toolkit.patch_stdout import patch_stdout
from prompt_toolkit.styles import Style
from prompt_toolkit.utils import get_cwidth
from prompt_toolkit.widgets import TextArea
try:
    from prompt_toolkit.cursor_shapes import CursorShape
    _STEADY_CURSOR = CursorShape.BLOCK
except (ImportError, AttributeError):
    _STEADY_CURSOR = None

from .terminal_ui import CursesConversationUI

# CYHOEDDUSS bright gold / bronze / orange / emerald ANSI palette
_RST = "\033[0m"
_BOLD = "\033[1m"
_DIM = "\033[2m"
_ITALIC = "\033[3m"
_GOLD_RGB = (255, 215, 0)
_BRONZE_RGB = (205, 127, 50)
_CREAM_RGB = (255, 245, 175)
_GOLD = "\033[38;5;220m"
_BRONZE = "\033[38;5;172m"
_BORDER = "\033[38;5;94m"
_EMERALD = "\033[38;5;108m"
_MUTED = "\033[38;5;244m"
_TEXT = "\033[38;5;252m"
_ORANGE = "\033[38;5;172m"
_ORANGE_BRIGHT = "\033[38;5;172m"
_LIGHT_GRAY = "\033[38;5;250m"
_DARK_GRAY = "\033[38;5;242m"
_TEAL = "\033[38;5;73m"
_ERROR = "\033[38;5;167m"

_KV_RE = re.compile(r"^(\s*[^:\n]{1,36}?\s*)(:)(\s*.*)$")
_INLINE_MD_RE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\[\d+\])")
_OK_WORDS = {"ON", "AKTIF", "TERBUKA", "TERSEDIA", "ONLINE", "OK", "BERHASIL"}
_ERR_WORDS = {"OFF", "NONAKTIF", "TERKUNCI", "OFFLINE", "GAGAL", "ERROR"}


def _rgb(color: tuple[int, int, int]) -> str:
    return f"\033[38;2;{color[0]};{color[1]};{color[2]}m"


def _lerp_rgb(
    a: tuple[int, int, int],
    b: tuple[int, int, int],
    t: float,
) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(a[0] + (b[0] - a[0]) * t),
        int(a[1] + (b[1] - a[1]) * t),
        int(a[2] + (b[2] - a[2]) * t),
    )


def _format_elapsed(seconds: float) -> str:
    elapsed = max(0.0, float(seconds))
    if elapsed >= 60:
        mins, secs = int(elapsed // 60), int(elapsed % 60)
        return f"{mins:02d}m{secs:02d}s"
    return f"{elapsed:4.1f}s"


class SlashCommandCompleter(Completer):
    """Completer showing all `/` commands with Indonesian descriptions."""

    def __init__(
        self,
        commands: Iterable[str],
        descriptions: dict[str, str] | None = None,
    ) -> None:
        self.commands = sorted(
            {
                str(cmd).strip()
                for cmd in commands
                if str(cmd).strip().startswith("/")
            }
        )
        self.descriptions = dict(descriptions or {})

    def get_completions(self, document, complete_event):
        raw = document.text_before_cursor
        if not raw.startswith("/"):
            return
        needle = raw.lower()
        for cmd in self.commands:
            if cmd.lower().startswith(needle):
                desc = self.descriptions.get(cmd, "")
                yield Completion(
                    cmd,
                    start_position=-len(raw),
                    display=cmd,
                    display_meta=desc,
                )


class HermesTerminalUI:
    """Scrollback-first terminal UI adapted from Hermes Classic CLI.

    Features a persistent bottom composer framed by bronze horizontal rules,
    a live ticking ``status_bar``, an ephemeral italic ``thinking`` shimmer
    ``spinner_widget`` (zero emojis or spinner glyphs), thread-safe scrollback
    output via ``run_in_terminal``, and boxed line-buffered streaming.
    """

    COMMAND_DESCRIPTIONS = CursesConversationUI.COMMAND_DESCRIPTIONS

    def __init__(
        self,
        status: str = "OFFLINE",
        title: str = "CYHOEDDUSS-MNEMOS",
        vault_status: str = "TERKUNCI",
        memory_status: str = "OFF",
        agent_status: str = "OFF",
        model_label: str = "",
        suggestions: Iterable[str] = (),
        output=None,
    ) -> None:
        self.status = str(status or "OFFLINE")
        self.title = str(title or "CYHOEDDUSS-MNEMOS")
        self.vault_status = str(vault_status or "TERKUNCI")
        self.memory_status = str(memory_status or "OFF")
        self.agent_status = str(agent_status or "OFF")
        self.model_label = str(model_label or "").strip()
        self.out = output if output is not None else sys.stdout

        all_commands = list(self.COMMAND_DESCRIPTIONS.keys())
        for item in suggestions or ():
            s = str(item).strip()
            if s.startswith("/") and s not in all_commands:
                all_commands.append(s)
        self.suggestions = tuple(all_commands)

        self._lock = threading.RLock()
        self._activity_stop = threading.Event()
        self._activity_thread: threading.Thread | None = None
        self._activity_label = "thinking"
        self._activity_tool_label = ""
        self._activity_start = 0.0
        self._activity_active = False
        self._activity_step = 0
        self._tool_calls_turn: list[dict[str, str]] = []
        self._tool_calls_last: list[dict[str, str]] = []
        self._tool_details_open = False

        self._busy = False
        self._cancel_callback = None
        self._turn_count = 0
        self._last_elapsed = 0.0
        self._turn_start = 0.0

        self._streaming = False
        self._stream_box_opened = False
        self._stream_has_output = False
        self._stream_buffer = ""
        self._stream_para_buf: list[str] = []
        self._stream_line_delay = 0.0
        self._stream_para_delay = 0.0
        self._stream_prev_blank = True
        self._header_printed = False

        self._app: Application | None = None
        self._last_invalidate = 0.0
        self._resizing = False
        self._last_term_size: tuple[int, int] | None = None
        self._scrollback_buffer: deque[str] = deque(maxlen=300)
        self._waiting_enter = False
        self._enter_event = threading.Event()
        self._worker_thread: threading.Thread | None = None
        self._pending_exit = False

        self._prompt_style = Style.from_dict(
            {
                "": "#FFD700",
                "input-area": "#FFD700",
                "prompt": "#FFD700 bold",
                "prompt-working": "#8B8682 italic",
                "input-rule": "#8A6D3B",
                "spinner": "#FFD700 italic",
                "spinner-dim": "#8B8682",
                "status-bar": "bg:#121212 #C0C0C0",
                "status-bar-strong": "bg:#121212 #D78700 bold",
                "status-bar-dim": "bg:#121212 #8B8682",
                "status-bar-good": "bg:#121212 #8FBC8F bold",
                "status-bar-warn": "bg:#121212 #FF8C00 bold",
                "status-bar-bad": "bg:#121212 #FF6B6B bold",
                "completion-menu": "bg:#0A0A0A #FFD700",
                "completion-menu.completion": "bg:#0A0A0A #FFD700",
                "completion-menu.completion.current": "bg:#3B2C00 #FFD700 bold",
                "completion-menu.meta.completion": "bg:#0A0A0A #A8A8A8",
                "completion-menu.meta.completion.current": "bg:#3B2C00 #FFE97F",
                "scrollbar.background": "bg:#0A0A0A",
                "scrollbar.button": "bg:#D78700",
            }
        )
        self._history = InMemoryHistory()

    # ------------------------------------------------------------------
    # Status setters (full ConversationUI contract)
    # ------------------------------------------------------------------
    def set_status(self, status: str) -> None:
        with self._lock:
            self.status = str(status or "OFFLINE")
        self._invalidate()

    def set_vault_status(self, status: str) -> None:
        with self._lock:
            self.vault_status = str(status or "TERKUNCI")
        self._invalidate()

    def set_memory_status(self, status: str) -> None:
        with self._lock:
            self.memory_status = str(status or "OFF")
        self._invalidate()

    def set_agent_status(self, status: str) -> None:
        with self._lock:
            self.agent_status = str(status or "OFF")
        self._invalidate()

    def set_model(self, provider: str | None = None, model: str | None = None) -> None:
        parts = [str(p).strip() for p in (provider, model) if p and str(p).strip()]
        with self._lock:
            self.model_label = " · ".join(parts)
        self._invalidate()

    # ------------------------------------------------------------------
    # Terminal geometry & throttled repaint (Hermes-style)
    # ------------------------------------------------------------------
    def _term_width(self) -> int:
        app = self._app
        if app is not None and getattr(app, "is_running", False):
            try:
                cols = app.output.get_size().columns
                if cols and cols > 0:
                    return max(32, int(cols))
            except Exception:
                pass
        try:
            cols = shutil.get_terminal_size((56, 24)).columns
        except Exception:
            cols = 56
        return max(32, int(cols or 56))

    def _box_width(self) -> int:
        return max(32, self._term_width() - 1)

    def _active_model_short(self) -> str:
        raw = self.model_label or "siap"
        if " · " in raw:
            raw = raw.split(" · ")[-1].strip()
        max_len = max(14, self._term_width() - 26)
        return raw if len(raw) <= max_len else raw[: max_len - 3] + "..."

    def _invalidate(self, min_interval: float = 0.08) -> None:
        if self._resizing:
            return
        app = self._app
        if app is None or not getattr(app, "is_running", False):
            return
        now = time.monotonic()
        if (now - self._last_invalidate) < min_interval:
            return
        self._last_invalidate = now
        try:
            app.invalidate()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Thread-safe coalescing scrollback emitter (reduces prompt flicker)
    # ------------------------------------------------------------------
    def _write_scrollback_now(self, text: str) -> None:
        """Print ANSI text using Hermes Agent's exact ``_cprint`` pattern.

        Routes cross-thread emissions through ``run_in_terminal`` via
        ``loop.call_soon_threadsafe`` + ``asyncio.ensure_future`` (fire-and-forget)
        so lines print cleanly above the prompt without racing redraws or
        waiting on ``patch_stdout``'s 200ms ``StdoutProxy`` buffer.
        """
        with self._lock:
            self._scrollback_buffer.append(text)
        app = self._app
        if app is None or not getattr(app, "is_running", False):
            try:
                self.out.write(text + "\n")
                self.out.flush()
            except Exception:
                pass
            return

        loop = getattr(app, "loop", None)
        if loop is None:
            try:
                print_formatted_text(ANSI(text))
            except Exception:
                try:
                    self.out.write(text + "\n")
                    self.out.flush()
                except Exception:
                    pass
            return

        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None
        except Exception:
            current_loop = None

        if current_loop is loop and loop.is_running():
            try:
                print_formatted_text(ANSI(text))
            except Exception:
                pass
            return

        def _schedule() -> None:
            try:
                coro = run_in_terminal(lambda: print_formatted_text(ANSI(text)))
                if coro is not None and (inspect.isawaitable(coro) or inspect.iscoroutine(coro)):
                    asyncio.ensure_future(coro)
            except Exception:
                pass

        try:
            loop.call_soon_threadsafe(_schedule)
        except Exception:
            try:
                print_formatted_text(ANSI(text))
            except Exception:
                pass

    def _emit_scrollback(self, text: str) -> None:
        self._write_scrollback_now(text)

    # ------------------------------------------------------------------
    # Styling & formatting helpers
    # ------------------------------------------------------------------
    def _style_status_value(self, value: str) -> str:
        upper = value.strip().upper()
        for tok in _OK_WORDS:
            if upper == tok or upper.startswith(f"{tok} "):
                return f"{_EMERALD}{value}{_RST}"
        for tok in _ERR_WORDS:
            if upper == tok or upper.startswith(f"{tok} "):
                return f"{_ERROR}{value}{_RST}"
        return f"{_TEXT}{value}{_RST}"

    def _style_inline(self, text: str) -> str:
        parts = _INLINE_MD_RE.split(text)
        out: list[str] = []
        for part in parts:
            if not part:
                continue
            if part.startswith("**") and part.endswith("**") and len(part) > 4:
                out.append(f"{_BOLD}{_GOLD}{part[2:-2]}{_RST}")
            elif part.startswith("`") and part.endswith("`") and len(part) > 2:
                out.append(f"{_TEAL}{part[1:-1]}{_RST}")
            elif part.startswith("[") and part.endswith("]") and part[1:-1].isdigit():
                out.append(f"{_ORANGE}[{_BOLD}{_GOLD}{part[1:-1]}{_RST}{_ORANGE}]{_RST}")
            else:
                out.append(f"{_TEXT}{part}{_RST}")
        return "".join(out)

    def _style_line(self, raw_line: str) -> str:
        stripped = raw_line.strip()
        if stripped.startswith("```"):
            self._in_code_block = not bool(getattr(self, "_in_code_block", False))
            return f"{_DIM}{_TEAL}{raw_line}{_RST}"
        if getattr(self, "_in_code_block", False):
            return f"{_TEAL}{raw_line}{_RST}"
        if not stripped:
            return ""
        if stripped.startswith("Error:") or stripped.startswith("[!]") or "HTTP 429" in stripped:
            return f"{_ERROR}{raw_line}{_RST}"
        if (
            "Menjalankan tool:" in stripped
            or stripped.startswith("Tool:")
            or stripped.startswith("⚙")
        ):
            body = stripped.lstrip("⚙").strip().lower()
            if ":" in body:
                head, tool_name = body.split(":", 1)
                return (
                    f"{_DIM}{_DARK_GRAY}⚙ {head}:{_RST} "
                    f"{_TEAL}{tool_name.strip()}{_RST}"
                )
            return f"{_DIM}{_DARK_GRAY}⚙ {body}{_RST}"
        if stripped.startswith("Waktu respons:") or stripped.startswith("Token:"):
            return f"{_DIM}{_DARK_GRAY}{raw_line.lower()}{_RST}"
        if stripped.startswith("✓") or stripped.startswith("Selesai"):
            return f"{_EMERALD}{raw_line}{_RST}"
        if stripped.startswith("#"):
            clean = stripped.lstrip("#").strip()
            return f"{_BOLD}{_GOLD}{clean}{_RST}"
        wrap_w = max(24, self._box_width())
        if stripped.startswith(("* ", "- ", "• ")):
            lead = " " * (len(raw_line) - len(raw_line.lstrip(" ")))
            wrapped = textwrap.wrap(
                raw_line,
                width=wrap_w,
                initial_indent="",
                subsequent_indent=lead + "  ",
                break_long_words=False,
                break_on_hyphens=False,
            ) or [raw_line]
            return "\n".join(self._style_inline(ln) for ln in wrapped)
        is_numbered = bool(re.match(r"^\s*\d+\.\s", raw_line))
        kv = _KV_RE.match(raw_line)
        if (
            kv
            and not is_numbered
            and kv.group(3).startswith(" ")
            and not kv.group(1).strip().lower().startswith("http")
            and "*" not in kv.group(1)
            and "`" not in kv.group(1)
        ):
            k, sep, v = kv.groups()
            lead_spaces = len(v) - len(v.lstrip(" "))
            prefix_w = len(k) + len(sep) + lead_spaces
            avail = max(16, self._box_width() - prefix_w)
            stripped_v = v.strip()
            if stripped_v and len(stripped_v) > avail:
                wrapped = textwrap.wrap(
                    stripped_v,
                    width=avail,
                    break_long_words=False,
                    break_on_hyphens=False,
                )
                first = (
                    f"{_GOLD}{k}{_MUTED}{sep}{' ' * lead_spaces}{_RST}"
                    f"{self._style_status_value(wrapped[0])}"
                )
                pad = " " * prefix_w
                rest = [f"{pad}{self._style_status_value(part)}" for part in wrapped[1:]]
                return "\n".join([first, *rest])
            return f"{_GOLD}{k}{_MUTED}{sep}{_RST}{self._style_status_value(v)}"
        lead = " " * (len(raw_line) - len(raw_line.lstrip(" ")))
        sub_indent = lead + "  " if is_numbered else lead
        wrapped = textwrap.wrap(
            raw_line,
            width=wrap_w,
            initial_indent="",
            subsequent_indent=sub_indent,
            break_long_words=False,
            break_on_hyphens=False,
        ) or [raw_line]
        return "\n".join(self._style_inline(ln) for ln in wrapped)

    def _status_divider(self, include_timer: bool = False) -> str:
        w = self._box_width()
        model = self._active_model_short()
        st = self.status.lower()
        s_col = (
            _EMERALD
            if self.status.upper() == "ONLINE"
            else _GOLD
            if self.status.upper() == "CHECKING"
            else _BRONZE
        )
        suffix = f" · {_format_elapsed(self._last_elapsed)}" if include_timer and self._last_elapsed > 0 else ""
        plain = f" {model} · {st}{suffix} "
        rem = max(0, w - 2 - get_cwidth(plain))
        return (
            f"{_BORDER}──{_RST}{_BOLD}{_ORANGE_BRIGHT} {model} {_MUTED}· "
            f"{s_col}{st}{_MUTED}{suffix} {_BORDER}{'─' * rem}{_RST}"
        )

    def _centered_divider(self, label: str = "✦ ◈ ✦") -> str:
        w = self._box_width()
        core = f" {label} " if label else ""
        if get_cwidth(core) >= w:
            return f"{_BORDER}{'─' * w}{_RST}"
        left = (w - get_cwidth(core)) // 2
        right = w - get_cwidth(core) - left
        return f"{_BORDER}{'─' * left}{_GOLD}{core}{_BORDER}{'─' * right}{_RST}"

    def _box_top(self, label: str) -> str:
        w = self._box_width()
        plain_label = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", label).strip()
        title = f" {plain_label} " if plain_label else ""
        fill = max(0, w - 2 - get_cwidth(title))
        return f"{_BORDER}╭─{_BOLD}{_ORANGE_BRIGHT}{title}{_RST}{_BORDER}{'─' * max(0, fill - 1)}╮{_RST}"

    def _box_bottom(self) -> str:
        w = self._box_width()
        return f"{_BORDER}╰{'─' * max(0, w - 2)}╯{_RST}"

    def render_header(self) -> None:
        with self._lock:
            v_col = _EMERALD if self.vault_status.upper() == "TERBUKA" else _ERROR
            m_col = _EMERALD if self.memory_status.upper() == "ON" else _ERROR
            a_col = _EMERALD if self.agent_status.upper() == "ON" else _ERROR
            model_line = (
                f"{_BRONZE}Model: {_GOLD}{self.model_label}{_RST}"
                if self.model_label
                else f"{_BRONZE}Intelligent & Secure AI Provider Gateway{_RST}"
            )
            meta_line = (
                f"{_BRONZE}Vault: {_RST}{v_col}{self.vault_status}{_RST}"
                f"{_BRONZE} | Mem: {_RST}{m_col}{self.memory_status}{_RST}"
                f"{_BRONZE} | Agent: {_RST}{a_col}{self.agent_status}{_RST}"
            )
            block = (
                f"{_BOLD}{_GOLD}{self.title}{_RST}\n"
                f"{model_line}\n"
                f"{meta_line}\n"
                f"{self._centered_divider('✦ ◈ ✦')}\n"
                f"{_MUTED}Ketik pesan atau {_GOLD}/{_MUTED} untuk daftar perintah.{_RST}"
            )
            self._emit_scrollback(block)
            self._header_printed = True

    # ------------------------------------------------------------------
    # Hermes-style live spinner widget (italic plain `thinking`, zero emoji)
    # ------------------------------------------------------------------
    def _clean_activity_label(self, label: str | None) -> str:
        text = str(label or "").strip()
        if not text:
            return "thinking"
        low = text.lower()
        if low.startswith("memikirkan") or low.startswith("thinking"):
            return "thinking"
        return text.rstrip(".")

    def _shimmer_thinking_fragments(self, text: str, step: int) -> list[tuple[str, str]]:
        dots = "." * ((step // 3) % 4)
        label = f"{text}{dots}"
        phase = (step * 0.9) % (len(label) + 10) - 5
        frags: list[tuple[str, str]] = []
        for idx, ch in enumerate(label):
            dist = abs(idx - phase)
            t = max(0.0, 1.0 - dist / 4.5)
            color = (
                _lerp_rgb(_BRONZE_RGB, _CREAM_RGB, (t - 0.5) * 2.0)
                if t > 0.5
                else _lerp_rgb(_BRONZE_RGB, _GOLD_RGB, t * 2.0)
            )
            hex_c = f"#{color[0]:02x}{color[1]:02x}{color[2]:02x}"
            frags.append((hex_c, ch))
        return frags

    def _get_spinner_fragments(self) -> list[tuple[str, str]]:
        with self._lock:
            if not self._activity_active:
                return []
            lbl = self._activity_label
            tool_lbl = self._activity_tool_label
            step = self._activity_step
            elapsed = time.monotonic() - self._activity_start if self._activity_start > 0 else 0.0
        frags: list[tuple[str, str]] = []
        frags.extend(self._shimmer_thinking_fragments(lbl, step))
        frags.append(("class:spinner-dim", f"  ({_format_elapsed(elapsed)})"))
        if tool_lbl and not self._tool_calls_turn:
            gear_frames = ("⚙", "⟳")
            gear = gear_frames[(step // 2) % len(gear_frames)]
            clean_tool = tool_lbl.lstrip("⚙").strip().lower()
            frags.append(("", "\n"))
            if ":" in clean_tool:
                head, tool_name = clean_tool.split(":", 1)
                frags.extend([
                    ("#6C6C6C", f"{gear} {head}: "),
                    ("#5FAFAF", tool_name.strip()),
                ])
            else:
                frags.append(("#6C6C6C", f"{gear} {clean_tool}"))
        return frags

    def _get_tool_detail_fragments(self) -> list[tuple[str, str]]:
        with self._lock:
            items = list(self._tool_calls_turn or self._tool_calls_last)
            width = max(24, self._term_width())
        if not items:
            return [("class:status-bar-dim", " [Detail Tool] Belum ada tool yang dijalankan. (TAB untuk tutup)")]
        shown = items[-6:]
        start_idx = len(items) - len(shown) + 1
        lines: list[tuple[str, str]] = [
            ("#5FAFAF bold", f" ── Detail Eksekusi Tool ({len(items)}) [TAB: tutup] "),
            ("class:status-bar-dim", "─" * max(0, width - 48)),
            ("", "\n"),
        ]
        for offset, item in enumerate(shown):
            idx = start_idx + offset
            ts = item.get("time") or "--:--:--"
            tool = item.get("tool") or "-"
            detail = (item.get("detail") or "").strip()
            line_txt = f"  {idx}. [{ts}] {tool}"
            if detail:
                line_txt += f" — {detail}"
            if len(line_txt) > width - 1:
                line_txt = line_txt[: width - 4] + "..."
            lines.append(("#5FAFAF", line_txt))
            if offset < len(shown) - 1:
                lines.append(("", "\n"))
        return lines

    def _get_status_bar_fragments(self) -> list[tuple[str, str]]:
        with self._lock:
            width = self._term_width()
            model = self._active_model_short()
            st_upper = self.status.upper()
            st_label = st_upper.lower()
            st_style = (
                "class:status-bar-good"
                if st_upper == "ONLINE"
                else "class:status-bar-bad"
            )
            turn_txt = f"turn {self._turn_count}"
            show_state = st_upper in ("ONLINE", "OFFLINE")
            active_tools = len(self._tool_calls_turn)
            last_tools = len(self._tool_calls_last)
            is_active = self._activity_active
            last_name = (
                self._tool_calls_turn[-1].get("tool", "")
                if self._tool_calls_turn
                else ""
            )
            if is_active and active_tools > 0:
                short_name = last_name if len(last_name) <= 18 else last_name[:15] + "..."
                if width < 48:
                    return [
                        ("#5FAFAF", f" ⚙ [{active_tools}] {short_name} "),
                        ("class:status-bar-dim", "[TAB] "),
                    ]
                return [
                    ("#5FAFAF", f" ⚙ [STATUS] Tool #{active_tools}: {short_name} "),
                    ("class:status-bar-dim", "[TAB: detail] "),
                ]
            if width < 48:
                frags = [
                    ("class:status-bar", " "),
                    (st_style, model),
                ]
                if show_state:
                    frags.extend([
                        ("class:status-bar-dim", " · "),
                        (st_style, st_label),
                    ])
                if last_tools > 0:
                    frags.append(("#5F875F", f" · ✅{last_tools}"))
                frags.append(("class:status-bar", " "))
                return frags
            frags = [
                ("class:status-bar", " "),
                (st_style, model),
            ]
            if show_state:
                frags.extend([
                    ("class:status-bar-dim", " · "),
                    (st_style, st_label),
                ])
            if last_tools > 0:
                frags.append(("#5F875F", f" · ✅ {last_tools} tool [TAB]"))
            else:
                frags.append(("class:status-bar-dim", f" · {turn_txt}"))
            frags.append(("class:status-bar", " "))
            return frags

    def begin_activity(self, label: str = "thinking") -> None:
        with self._lock:
            self.stop_activity()
            self._activity_label = self._clean_activity_label(label)
            self._activity_start = time.monotonic()
            self._activity_tool_label = ""
            self._tool_calls_turn = []
            self._tool_details_open = False
            self._activity_active = True
            self._activity_step = 0
            self._activity_stop.clear()

        def _worker() -> None:
            while not self._activity_stop.is_set():
                with self._lock:
                    if not self._activity_active:
                        break
                    self._activity_step += 1
                self._invalidate(min_interval=0.06)
                self._activity_stop.wait(0.10)

        thread = threading.Thread(target=_worker, daemon=True)
        self._activity_thread = thread
        thread.start()
        self._invalidate(min_interval=0.0)

    def record_tool_call(self, name: str, detail: str = "", ts: str = "") -> None:
        tool_name = str(name or "").strip()
        if not tool_name:
            return
        with self._lock:
            self._tool_calls_turn.append({
                "time": str(ts or ""),
                "tool": tool_name,
                "detail": str(detail or ""),
            })
            self._activity_tool_label = f"Tool #{len(self._tool_calls_turn)}: {tool_name}"
            if not self._activity_active:
                self.begin_activity(self._activity_label or "thinking")
        self._invalidate(min_interval=0.05)

    def update_activity(self, label: str) -> None:
        cleaned = self._clean_activity_label(label)
        with self._lock:
            if "tool" in cleaned.lower():
                self._activity_tool_label = cleaned
                if not self._activity_active:
                    self.begin_activity(self._activity_label or "thinking")
                    return
            else:
                self._activity_label = cleaned
                if not self._activity_active:
                    self.begin_activity(self._activity_label)
                    return
        self._invalidate(min_interval=0.0)

    def stop_activity(self) -> None:
        thread: threading.Thread | None = None
        completed_tools = 0
        with self._lock:
            if not self._activity_active and self._activity_thread is None:
                return
            self._activity_active = False
            self._activity_tool_label = ""
            if self._tool_calls_turn:
                completed_tools = len(self._tool_calls_turn)
                self._tool_calls_last = list(self._tool_calls_turn)
                self._tool_calls_turn = []
            self._activity_stop.set()
            thread = self._activity_thread
            self._activity_thread = None
            if self._activity_start > 0:
                elapsed = time.monotonic() - self._activity_start
                if elapsed > 0:
                    self._last_elapsed = elapsed
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=0.3)
        if completed_tools > 0:
            self._emit_scrollback(
                f"{_DIM}{_EMERALD}✅ Selesai: {completed_tools} tool berhasil "
                f"dieksekusi (Tekan TAB untuk detail){_RST}"
            )
        self._invalidate(min_interval=0.0)

    # ------------------------------------------------------------------
    # Scrollback writing & boxed streaming (Hermes pattern)
    # ------------------------------------------------------------------
    def write(self, value: str = "", compact: bool = False) -> None:
        text = str(value)
        stripped = text.strip()
        is_tool_line = (
            "Menjalankan tool:" in stripped
            or stripped.startswith("Tool:")
            or stripped.startswith("⚙")
        )
        if is_tool_line:
            tool_name = stripped.split(":", 1)[1].strip() if ":" in stripped else stripped.lstrip("⚙").strip()
            self.record_tool_call(tool_name)
            return
        self.stop_activity()
        if not text:
            self._emit_scrollback("")
            return
        with self._lock:
            lines = text.splitlines()
            styled_lines = [self._style_line(line) for line in lines]
            self._emit_scrollback("\n".join(styled_lines))

    def _flush_para_buf(self, add_blank: bool = False) -> tuple[str, float]:
        """Pop buffered paragraph (caller emits OUTSIDE self._lock)."""
        if not self._stream_para_buf and not add_blank:
            return "", 0.0
        parts = list(self._stream_para_buf)
        self._stream_para_buf.clear()
        if add_blank:
            parts.append("")
        if not parts:
            return "", 0.0
        self._stream_has_output = True
        delay = self._stream_para_delay if (self._stream_para_delay > 0 and add_blank) else 0.0
        return "\n".join(parts), delay

    def _emit_stream_line_locked(self, raw_line: str) -> tuple[str, float]:
        if not raw_line.strip():
            was_blank = self._stream_prev_blank
            self._stream_prev_blank = True
            payload, delay = self._flush_para_buf(add_blank=True)
            return payload, (0.0 if was_blank else delay)
        self._stream_prev_blank = False
        styled = self._style_line(raw_line)
        self._stream_para_buf.append(styled)
        payload, _ = self._flush_para_buf(add_blank=False)
        return payload, self._stream_line_delay

    def _emit_stream_line(self, raw_line: str) -> None:
        with self._lock:
            payload, _ = self._emit_stream_line_locked(raw_line)
        if payload:
            self._emit_scrollback(payload)

    def begin_stream(self, prefix: str = "") -> None:
        self.stop_activity()
        with self._lock:
            self._streaming = True
            self._stream_has_output = False
            self._stream_box_opened = True
            self._stream_buffer = ""
            self._stream_prev_blank = True
            header_label = (
                str(prefix).strip()
                if prefix and str(prefix).strip()
                else (self.model_label or self._active_model_short())
            )
            self._stream_para_buf = [self._box_top(header_label)]

    def write_stream(self, chunk: str) -> None:
        if not chunk:
            return
        emits: list[tuple[str, float]] = []
        with self._lock:
            if self._activity_active:
                self._activity_active = False
                self._activity_stop.set()
            if not self._streaming:
                self._streaming = True
                self._stream_has_output = False
                self._stream_box_opened = True
                self._stream_buffer = ""
                header_label = self.model_label or self._active_model_short()
                self._stream_para_buf = [self._box_top(header_label)]
            self._stream_buffer += str(chunk)
            while "\n" in self._stream_buffer:
                line, self._stream_buffer = self._stream_buffer.split("\n", 1)
                payload, delay = self._emit_stream_line_locked(line)
                if payload:
                    emits.append((payload, delay))
        for payload, _ in emits:
            self._emit_scrollback(payload)

    def finish_stream(self) -> None:
        emits: list[tuple[str, float]] = []
        with self._lock:
            if self._stream_buffer:
                payload, delay = self._emit_stream_line_locked(self._stream_buffer)
                if payload:
                    emits.append((payload, delay))
                self._stream_buffer = ""
            self._in_code_block = False
            if self._stream_box_opened:
                self._stream_para_buf.append(self._box_bottom())
                self._stream_box_opened = False
            if self._stream_para_buf:
                payload, delay = self._flush_para_buf(add_blank=False)
                if payload:
                    emits.append((payload, delay))
            self._streaming = False
            self._stream_has_output = False
        for payload, _ in emits:
            self._emit_scrollback(payload)

    def stream_text_smooth(
        self,
        text: str,
        prefix: str = "",
        chunk_size: int = 3,
        delay_sec: float = 0.025,
    ) -> None:
        self.begin_stream(prefix=prefix)
        for line in str(text or "").splitlines():
            self._emit_stream_line(line)
        self.finish_stream()

    # ------------------------------------------------------------------
    # Modal helpers (safe on both worker thread and standalone)
    # ------------------------------------------------------------------
    def suspend_call(self, callback: Callable, *args, **kwargs):
        self.stop_activity()
        app = self._app
        if app is not None and getattr(app, "is_running", False):
            result_box: dict[str, object] = {}
            err_box: dict[str, BaseException] = {}
            done = threading.Event()
            loop = getattr(app, "loop", None)

            def _run() -> None:
                try:
                    result_box["value"] = callback(*args, **kwargs)
                except BaseException as exc:
                    err_box["exc"] = exc
                finally:
                    done.set()

            def _schedule() -> None:
                try:
                    res = run_in_terminal(_run)
                    if asyncio.isfuture(res) or asyncio.iscoroutine(res):
                        asyncio.ensure_future(res)
                except BaseException as exc:
                    err_box["exc"] = exc
                    done.set()

            if loop is not None and loop.is_running():
                try:
                    current_loop = asyncio.get_running_loop()
                except RuntimeError:
                    current_loop = None
                if current_loop is loop:
                    _run()
                else:
                    loop.call_soon_threadsafe(_schedule)
                    done.wait()
                if "exc" in err_box:
                    raise err_box["exc"]
                return result_box.get("value")
        return callback(*args, **kwargs)

    def set_cancel_callback(self, callback) -> None:
        with self._lock:
            self._cancel_callback = callback if callable(callback) else None

    def request_cancel(self) -> bool:
        with self._lock:
            cb = self._cancel_callback
        if cb is None:
            return False
        try:
            return bool(cb())
        except Exception:
            return False

    def confirm(self, tool_name: str, preview: str = "", arguments=None, choices=None, reason: str = ""):
        """Ask for tool confirmation safely while suspending prompt_toolkit UI."""
        del arguments
        from .permission_policy import (
            PermissionChoice,
            format_permission_prompt,
            parse_permission_choice,
        )

        def _ask():
            import os as _cf_os, shutil as _cf_sh, textwrap as _cf_tw
            _w = max(28, _cf_sh.get_terminal_size((60, 20)).columns - 2)
            _red = "" if _cf_os.environ.get("NO_COLOR") else "\033[1;38;2;255;85;85m"
            _rst = "" if _cf_os.environ.get("NO_COLOR") else "\033[0m"
            lines = [f"\n{_red}⚠ Konfirmasi tool '{tool_name}':{_rst}"]
            if reason:
                for _ln in _cf_tw.wrap(f"Alasan: {reason}", width=_w, break_long_words=False, break_on_hyphens=False) or [f"Alasan: {reason}"]:
                    lines.append(f"{_red}{_ln}{_rst}")
            if preview:
                for _ln in _cf_tw.wrap(preview, width=max(24, _w - 2), break_long_words=False, break_on_hyphens=False) or [preview]:
                    lines.append(f"  {_ln}")
            header = "\n".join(lines) + "\n"
            out = getattr(sys, "__stdout__", None) or sys.stdout
            try:
                out.write(header)
                out.flush()
            except Exception:
                print(header, end="", flush=True)
            try:
                answer = input(format_permission_prompt(choices))
            except (EOFError, KeyboardInterrupt):
                return PermissionChoice.DENY if choices is not None else False
            parsed = parse_permission_choice(answer, choices)
            if choices is not None:
                return parsed
            return parsed != PermissionChoice.DENY

        try:
            result = self.suspend_call(_ask)
            return result if choices is not None else bool(result)
        except Exception:
            return PermissionChoice.DENY if choices is not None else False


    def wait_for_enter(
        self,
        prompt: str = "Tekan Enter untuk kembali ke percakapan...",
    ) -> None:
        self.stop_activity()
        app = self._app
        if app is None or not getattr(app, "is_running", False):
            try:
                input(f"\n{_MUTED}{prompt}{_RST}")
            except (EOFError, KeyboardInterrupt):
                return
            return
        self._waiting_enter = True
        self._enter_event.clear()
        self._emit_scrollback(f"\n{_MUTED}{prompt}{_RST}")
        self._invalidate(min_interval=0.0)
        self._enter_event.wait()
        self._waiting_enter = False
        self._invalidate(min_interval=0.0)

    # ------------------------------------------------------------------
    # Persistent Hermes-style prompt_toolkit Application loop
    # ------------------------------------------------------------------
    def run(
        self,
        on_line: Callable[[str], object],
        should_continue: Callable[[], bool] = lambda: True,
    ) -> None:
        if not self._header_printed:
            self.render_header()

        completer = SlashCommandCompleter(
            self.suggestions, self.COMMAND_DESCRIPTIONS
        )

        def _get_prompt() -> list[tuple[str, str]]:
            if self._waiting_enter:
                return [("class:prompt-working", "↵ ")]
            if self._busy:
                return [("class:prompt-working", "· ")]
            return [("class:prompt", "❯ ")]

        input_area = TextArea(
            height=Dimension(min=1, max=6, preferred=1),
            prompt=_get_prompt,
            style="class:input-area",
            multiline=False,
            wrap_lines=True,
            history=self._history,
            completer=completer,
            complete_while_typing=True,
        )

        def _input_height() -> int:
            try:
                doc = input_area.buffer.document
                avail = max(12, self._term_width() - 3)
                visual = 0
                for line in doc.lines:
                    lw = get_cwidth(line)
                    visual += max(1, -(-lw // avail)) if lw > 0 else 1
                return min(max(visual, 1), 6)
            except Exception:
                return 1

        input_area.window.height = _input_height

        def _spinner_height() -> int:
            if not self._activity_active:
                return 0
            return 2 if (self._activity_tool_label and not self._tool_calls_turn) else 1

        spinner_widget = ConditionalContainer(
            Window(
                content=FormattedTextControl(self._get_spinner_fragments),
                height=_spinner_height,
                wrap_lines=False,
            ),
            filter=Condition(lambda: bool(self._activity_active)),
        )

        def _detail_panel_height() -> int:
            if not self._tool_details_open:
                return 0
            items = self._tool_calls_turn or self._tool_calls_last
            if not items:
                return 1
            return min(len(items), 6) + 1

        tool_detail_panel = ConditionalContainer(
            Window(
                content=FormattedTextControl(self._get_tool_detail_fragments),
                height=_detail_panel_height,
                wrap_lines=False,
            ),
            filter=Condition(lambda: bool(self._tool_details_open)),
        )

        status_bar = Window(
            content=FormattedTextControl(self._get_status_bar_fragments),
            height=1,
            wrap_lines=False,
        )

        input_rule_top = Window(
            char="─",
            height=1,
            style="class:input-rule",
        )
        input_rule_bot = Window(
            char="─",
            height=1,
            style="class:input-rule",
        )
        completions_menu = CompletionsMenu(max_height=6, scroll_offset=1)

        layout = Layout(
            HSplit(
                [
                    Window(height=0),
                    spinner_widget,
                    tool_detail_panel,
                    status_bar,
                    input_rule_top,
                    input_area,
                    input_rule_bot,
                    completions_menu,
                ]
            ),
            focused_element=input_area,
        )

        kb = KeyBindings()

        def _submit_worker(text: str) -> None:
            try:
                self._turn_count += 1
                self._turn_start = time.monotonic()
                self._emit_scrollback(
                    f"{self._status_divider(include_timer=False)}\n"
                    f"{_BOLD}{_GOLD}" + "\n".join(textwrap.wrap(text, width=max(20, self._box_width()), initial_indent="● ", subsequent_indent="  ", break_long_words=False, break_on_hyphens=False) or [f"● {text}"]) + f"{_RST}"
                )
                result = on_line(text)
                if result is False or not should_continue():
                    self._pending_exit = True
            except KeyboardInterrupt:
                self.stop_activity()
                self._emit_scrollback(f"{_MUTED}Permintaan dibatalkan.{_RST}")
            except Exception as exc:
                self.stop_activity()
                self._emit_scrollback(f"{_ERROR}Error: {exc}{_RST}")
            finally:
                self.stop_activity()
                if self._turn_start > 0:
                    self._last_elapsed = time.monotonic() - self._turn_start
                self._busy = False
                self._invalidate(min_interval=0.0)
                if self._pending_exit or not should_continue():
                    app = self._app
                    if app is not None and getattr(app, "is_running", False):
                        try:
                            app.exit()
                        except Exception:
                            pass

        @kb.add("enter")
        def _handle_enter(event) -> None:
            buf = input_area.buffer
            # If completion menu is open and a command is selected, apply it
            if buf.complete_state and buf.complete_state.current_completion is not None:
                comp = buf.complete_state.current_completion
                buf.apply_completion(comp)
                if not comp.text.startswith("/"):
                    return
            if self._waiting_enter:
                buf.reset()
                self._enter_event.set()
                return
            raw = buf.text
            cleaned = raw.strip()
            buf.reset()
            if not cleaned:
                return
            if self._busy:
                self._emit_scrollback(
                    f"{_MUTED}Sedang memproses permintaan sebelumnya...{_RST}"
                )
                return
            self._history.append_string(cleaned)
            # Keep completer in sync if suggestions changed dynamically
            completer.commands = sorted(
                {str(c).strip() for c in self.suggestions if str(c).strip().startswith("/")}
            )
            self._busy = True
            self._invalidate(min_interval=0.0)
            t = threading.Thread(target=_submit_worker, args=(cleaned,), daemon=True)
            self._worker_thread = t
            t.start()

        @kb.add("tab", eager=True)
        def _handle_tab(event) -> None:
            buf = input_area.buffer
            if buf.complete_state:
                buf.complete_next()
                return
            if buf.text.lstrip().startswith("/"):
                buf.start_completion(select_first=True)
                return
            with self._lock:
                has_items = bool(self._tool_calls_turn or self._tool_calls_last or self._activity_active)
                if has_items or self._tool_details_open:
                    self._tool_details_open = not self._tool_details_open
            try:
                event.app.invalidate()
            except Exception:
                self._invalidate(min_interval=0.0)

        @kb.add("c-c")
        def _handle_ctrl_c(event) -> None:
            if self._waiting_enter:
                self._enter_event.set()
                return
            if self._busy:
                triggered = self.request_cancel()
                if triggered:
                    self._emit_scrollback(f"{_MUTED}Membatalkan...{_RST}")
                else:
                    self._emit_scrollback(f"{_MUTED}Sedang berhenti...{_RST}")
                return
            if input_area.buffer.text:
                input_area.buffer.reset()
                return
            event.app.exit()

        @kb.add("c-d")
        def _handle_ctrl_d(event) -> None:
            if self._waiting_enter:
                self._enter_event.set()
                return
            if not self._busy and not input_area.buffer.text:
                event.app.exit()

        app = Application(
            layout=layout,
            key_bindings=kb,
            style=self._prompt_style,
            full_screen=False,
            mouse_support=False,
            **({"cursor": _STEADY_CURSOR} if _STEADY_CURSOR is not None else {}),
        )
        self._app = app
        # Exact Hermes cli.py (L14364-14404) patch: suppress prompt_toolkit's
        # bottom-cursor reserve-vertical-space jump that shakes non-fullscreen UIs.
        try:
            import prompt_toolkit.renderer as _pt_renderer
            from prompt_toolkit.renderer import _output_screen_diff as _orig_osd

            if not getattr(_pt_renderer, "_cyhoedduss_osd_patched", False):
                def _patched_output_screen_diff(
                    _app, output, screen, current_pos, color_depth,
                    previous_screen, last_style, is_done, full_screen,
                    attrs_for_style_string, style_string_has_style,
                    size, previous_width,
                ):
                    try:
                        if (
                            previous_screen is not None
                            and hasattr(previous_screen, "height")
                            and previous_width == getattr(size, "columns", previous_width)
                            and previous_screen.height < screen.height
                        ):
                            previous_screen.height = screen.height
                    except Exception:
                        pass
                    return _orig_osd(
                        _app, output, screen, current_pos, color_depth,
                        previous_screen, last_style, is_done, full_screen,
                        attrs_for_style_string, style_string_has_style,
                        size, previous_width,
                    )

                _pt_renderer._output_screen_diff = _patched_output_screen_diff
                _pt_renderer._cyhoedduss_osd_patched = True
        except Exception:
            pass
        try:
            _init_sz = app.output.get_size()
            self._last_term_size = (int(_init_sz.columns), int(_init_sz.rows))
        except Exception:
            self._last_term_size = None

        _orig_on_resize = getattr(app, "_on_resize", None)
        _resize_timer: list[threading.Timer | None] = [None]

        def _term_seq(seq: str) -> None:
            out = getattr(sys, "__stdout__", None)
            if out is None:
                return
            try:
                out.write(seq)
                out.flush()
            except Exception:
                pass

        if callable(_orig_on_resize):
            def _apply_resize() -> None:
                _term_seq("\033[?2026h")
                try:
                    cur_size = None
                    try:
                        s = app.output.get_size()
                        cur_size = (int(s.columns), int(s.rows))
                    except Exception:
                        pass
                    width_changed = (
                        cur_size is not None
                        and self._last_term_size is not None
                        and cur_size[0] != self._last_term_size[0]
                    )
                    if cur_size is not None:
                        self._last_term_size = cur_size
                    if width_changed:
                        try:
                            out = getattr(sys, "__stdout__", None)
                            if out is not None:
                                with self._lock:
                                    snapshot = list(self._scrollback_buffer)
                                out.write("\033[3J\033[2J\033[H")
                                if snapshot:
                                    out.write("\n".join(snapshot).replace("\r\n", "\n").replace("\n", "\r\n") + "\r\n")
                                out.flush()
                                app.renderer.reset()
                            else:
                                _orig_on_resize()
                        except Exception:
                            _orig_on_resize()
                    else:
                        _orig_on_resize()
                except Exception:
                    pass
                finally:
                    self._resizing = False
                    self._invalidate(min_interval=0.0)
                    _term_seq("\033[?2026l\033[?25h")

            def _debounced_on_resize() -> None:
                if not self._resizing:
                    self._resizing = True
                    _term_seq("\033[?25l")
                prev = _resize_timer[0]
                if prev is not None:
                    try:
                        prev.cancel()
                    except Exception:
                        pass

                def _fire() -> None:
                    try:
                        if self._app is app and getattr(app, "is_running", False):
                            loop = getattr(app, "loop", None)
                            if loop is not None and loop.is_running():
                                loop.call_soon_threadsafe(_apply_resize)
                            else:
                                _apply_resize()
                        else:
                            self._resizing = False
                            _term_seq("\033[?2026l\033[?25h")
                    except Exception:
                        self._resizing = False
                        _term_seq("\033[?2026l\033[?25h")

                t = threading.Timer(0.15, _fire)
                t.daemon = True
                _resize_timer[0] = t
                t.start()

            app._on_resize = _debounced_on_resize

        try:
            with patch_stdout():
                app.run()
        except (EOFError, KeyboardInterrupt, BrokenPipeError):
            pass
        finally:
            if _resize_timer[0] is not None:
                try:
                    _resize_timer[0].cancel()
                except Exception:
                    pass
            _term_seq("\033[?2026l\033[?25h")
            self._resizing = False
            self.stop_activity()
            self._app = None
