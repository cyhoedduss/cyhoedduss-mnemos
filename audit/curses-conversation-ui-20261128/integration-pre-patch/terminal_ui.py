"""Curses-based three-zone UI for CYHOEDDUSS conversation mode."""

import curses
import re
import textwrap


ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


class CursesConversationUI:
    """Fixed header and prompt with a scrollable conversation area."""

    def __init__(self, status="OFFLINE", title="CYHOEDDUSS NEXUS"):
        self.status = status
        self.title = title
        self.lines = []
        self.input_buffer = ""
        self.scroll_offset = 0
        self.screen = None
        self.running = False

    def set_status(self, status):
        self.status = str(status)
        self._draw()

    def write(self, value=""):
        """Append one complete application output line."""
        value = ANSI_ESCAPE.sub("", str(value))

        if not value:
            return

        if self.lines and self.lines[-1]:
            self.lines.append("")

        parts = value.split("\n")
        self.lines.append(parts[0])
        self.lines.extend(parts[1:])
        self._stream_active = False
        self.scroll_offset = 0
        self._draw()

    def write_stream(self, chunk):
        """Append streamed response chunks to the current response line."""
        chunk = ANSI_ESCAPE.sub("", str(chunk))

        if not getattr(self, "_stream_active", False):
            if self.lines and self.lines[-1]:
                self.lines.append("")
            if not self.lines:
                self.lines.append("")
            self._stream_active = True

        parts = chunk.split("\n")
        self.lines[-1] += parts[0]
        self.lines.extend(parts[1:])
        self.scroll_offset = 0
        self._draw()

    def finish_stream(self):
        """Mark the current streamed response as complete."""
        self._stream_active = False

    def _wrapped_lines(self, width):
        result = []

        for line in self.lines:
            if not line:
                result.append("")
                continue

            result.extend(textwrap.wrap(
                line,
                width=max(1, width),
                replace_whitespace=True,
                drop_whitespace=True,
                break_long_words=True,
                break_on_hyphens=False,
            ) or [""])

        return result

    def _safe_add(self, y, x, value, width, attr=0):
        if width <= 0:
            return

        try:
            self.screen.addnstr(y, x, str(value), width, attr)
        except curses.error:
            pass

    def _draw(self):
        if self.screen is None:
            return

        try:
            height, width = self.screen.getmaxyx()

            if height < 5 or width < 20:
                self.screen.erase()
                self._safe_add(
                    0, 0, "Perbesar terminal agar UI dapat ditampilkan.",
                    max(1, width - 1),
                )
                self.screen.refresh()
                return

            self.screen.erase()

            title = self.title
            status = "● " + self.status
            gap = max(1, width - len(title) - len(status) - 1)
            header = title + (" " * gap) + status

            self._safe_add(
                0, 0, header, width - 1, curses.A_BOLD
            )
            self._safe_add(
                1, 0, "Intelligent & Secure AI Provider Gateway",
                width - 1,
            )
            self._safe_add(
                2, 0, "─" * (width - 1), width - 1
            )

            chat_top = 3
            chat_bottom = height - 2
            chat_height = max(1, chat_bottom - chat_top + 1)

            wrapped = self._wrapped_lines(width - 1)
            end = max(0, len(wrapped) - self.scroll_offset)
            start = max(0, end - chat_height)
            visible = wrapped[start:end]

            for index, line in enumerate(visible):
                self._safe_add(
                    chat_top + index, 0, line, width - 1
                )

            self._safe_add(
                height - 2, 0, "─" * (width - 1), width - 1
            )

            prompt = "Kamu > " + self.input_buffer
            self._safe_add(
                height - 1, 0, prompt, width - 1, curses.A_BOLD
            )

            cursor_x = min(
                width - 1,
                len("Kamu > ") + len(self.input_buffer),
            )
            try:
                self.screen.move(height - 1, cursor_x)
            except curses.error:
                pass

            self.screen.refresh()

        except curses.error:
            pass

    def _read_input(self):
        self.input_buffer = ""
        self._draw()

        while self.running:
            try:
                key = self.screen.get_wch()
            except curses.error:
                continue

            if key == curses.KEY_RESIZE:
                self._draw()
                continue

            if key in ("\n", "\r", curses.KEY_ENTER):
                value = self.input_buffer
                self.input_buffer = ""
                self.write("Kamu > " + value)
                return value

            if key in (curses.KEY_BACKSPACE, "\b", "\x7f"):
                self.input_buffer = self.input_buffer[:-1]
                self._draw()
                continue

            if key == curses.KEY_PPAGE:
                self.scroll_offset += 5
                self._draw()
                continue

            if key == curses.KEY_NPAGE:
                self.scroll_offset = max(0, self.scroll_offset - 5)
                self._draw()
                continue

            if key in (curses.KEY_UP,):
                self.scroll_offset += 5
                self._draw()
                continue

            if key in (curses.KEY_DOWN,):
                self.scroll_offset = max(0, self.scroll_offset - 5)
                self._draw()
                continue

            if key == curses.KEY_HOME:
                height, width = self.screen.getmaxyx()
                total = len(self._wrapped_lines(max(1, width - 1)))
                self.scroll_offset = total
                self._draw()
                continue

            if key == curses.KEY_END:
                self.scroll_offset = 0
                self._draw()
                continue

            if key == "\x1b":
                return None

            if isinstance(key, str) and key.isprintable():
                self.input_buffer += key
                self._draw()

        return None

    def _main(self, screen, on_line, should_continue):
        self.screen = screen
        self.running = True

        try:
            curses.curs_set(1)
        except curses.error:
            pass

        try:
            screen.keypad(True)
            screen.timeout(-1)
            self._draw()

            while self.running and should_continue():
                line = self._read_input()

                if line is None:
                    break

                if line.strip().lower() in ("/back", "/menu"):
                    break

                if line.strip():
                    on_line(line)

                self._draw()

        finally:
            self.running = False
            self.screen = None

    def run(self, on_line, should_continue=lambda: True):
        """Run the curses interface; return after /back, /menu, or Esc."""
        return curses.wrapper(
            self._main, on_line, should_continue
        )
