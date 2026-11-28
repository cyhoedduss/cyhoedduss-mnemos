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
        self.line_colors = []
        self.color_pairs = {}
        self.input_buffer = ""
        self.scroll_offset = 0
        self.screen = None
        self.running = False

    def set_status(self, status):
        self.status = str(status)
        self._draw()

    def _color_attr(self, rgb=None):
        if not self.color_pairs or rgb is None:
            return 0

        red, green, blue = rgb
        if green >= red and green >= blue:
            name = "mint"
        elif blue >= red and blue >= green:
            name = "cyan"
        else:
            name = "red"

        pair = self.color_pairs.get(name)
        return curses.color_pair(pair) if pair else 0

    def _extract_color(self, value):
        match = re.search(
            r"\x1b\[38;2;(\d+);(\d+);(\d+)m",
            value,
        )
        return tuple(map(int, match.groups())) if match else None

    def _init_colors(self):
        self.color_pairs = {}
        try:
            if not curses.has_colors():
                return

            curses.start_color()
            try:
                curses.use_default_colors()
            except curses.error:
                pass

            definitions = (
                ("mint", curses.COLOR_GREEN),
                ("cyan", curses.COLOR_CYAN),
                ("red", curses.COLOR_RED),
            )
            for pair_id, (name, color) in enumerate(definitions, 1):
                try:
                    curses.init_pair(pair_id, color, -1)
                    self.color_pairs[name] = pair_id
                except curses.error:
                    pass
        except curses.error:
            self.color_pairs = {}

    def write(self, value=""):
        """Append one complete application output line."""
        raw = str(value)
        if not raw:
            return

        attr = self._color_attr(self._extract_color(raw))
        value = ANSI_ESCAPE.sub("", raw)
        if not value:
            return

        if self.lines and self.lines[-1]:
            self.lines.append("")
            self.line_colors.append(0)

        parts = value.split("\n")
        for part in parts:
            self.lines.append(part)
            self.line_colors.append(attr)

        self._stream_active = False
        self.scroll_offset = 0
        self._draw()

    def begin_stream(self, prefix=""):
        """Start a streamed response with an optional colored prefix."""
        self.write(prefix)
        self._stream_active = True

    def write_stream(self, chunk):
        """Append streamed response chunks to the current response line."""
        chunk = ANSI_ESCAPE.sub("", str(chunk))
        if not chunk:
            return

        if not getattr(self, "_stream_active", False):
            if self.lines and self.lines[-1]:
                self.lines.append("")
                self.line_colors.append(0)
            if not self.lines:
                self.lines.append("")
                self.line_colors.append(0)
            self._stream_active = True

        parts = chunk.split("\n")
        self.lines[-1] += parts[0]
        for part in parts[1:]:
            self.lines.append(part)
            self.line_colors.append(0)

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

    def _wrapped_colors(self, width):
        result = []
        for index, line in enumerate(self.lines):
            attr = self.line_colors[index] if index < len(self.line_colors) else 0
            count = (
                len(textwrap.wrap(
                    line,
                    width=max(1, width),
                    replace_whitespace=True,
                    drop_whitespace=True,
                    break_long_words=True,
                    break_on_hyphens=False,
                ) or [""])
                if line else 1
            )
            result.extend([attr] * count)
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
            status_color = (
                "mint" if self.status == "ONLINE"
                else "cyan" if self.status == "CHECKING"
                else "red"
            )
            self._safe_add(
                0, 0, title, len(title),
                curses.A_BOLD | self._color_attr((112, 221, 181)),
            )
            self._safe_add(0, len(title), " " * gap, gap)

            status_pair = self.color_pairs.get(status_color)
            status_attr = (
                curses.A_BOLD | curses.color_pair(status_pair)
                if status_pair else curses.A_BOLD
            )
            self._safe_add(
                0, len(title) + gap, status,
                max(1, width - len(title) - gap - 1), status_attr,
            )
            self._safe_add(
                1, 0, "Intelligent & Secure AI Provider Gateway",
                width - 1, self._color_attr((85, 199, 232)),
            )
            self._safe_add(
                2, 0, "─" * (width - 1), width - 1,
                self._color_attr((85, 199, 232)),
            )

            chat_top = 3
            chat_bottom = height - 2
            chat_height = max(1, chat_bottom - chat_top + 1)

            wrapped = self._wrapped_lines(width - 1)
            end = max(0, len(wrapped) - self.scroll_offset)
            start = max(0, end - chat_height)
            visible = wrapped[start:end]

            visible_attrs = self._wrapped_colors(width - 1)[start:end]
            for index, line in enumerate(visible):
                attr = visible_attrs[index] if index < len(visible_attrs) else 0
                self._safe_add(
                    chat_top + index, 0, line, width - 1, attr
                )

            self._safe_add(
                height - 2, 0, "─" * (width - 1), width - 1,
                self._color_attr((85, 199, 232)),
            )

            prompt = "Kamu > " + self.input_buffer
            self._safe_add(
                height - 1, 0, prompt, width - 1,
                curses.A_BOLD | self._color_attr((112, 221, 181)),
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
            self._init_colors()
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
