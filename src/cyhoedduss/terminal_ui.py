"""Curses-based three-zone UI for CYHOEDDUSS conversation mode."""

import curses
import os
import re
import textwrap


ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


class CursesConversationUI:
    """Fixed header and prompt with a scrollable conversation area."""

    def __init__(
        self,
        status="OFFLINE",
        title="CYHOEDDUSS-MNEMOS",
        suggestions=None,
        vault_status="TERKUNCI",
        memory_status="OFF",
        model_label="",
    ):
        self.status = status
        self.vault_status = str(vault_status)
        self.memory_status = str(memory_status)
        self.title = title
        self.model_label = str(model_label or "")
        self.lines = []
        self.line_colors = []
        self.color_pairs = {}
        self.input_buffer = ""
        self.scroll_offset = 0
        self.screen = None
        self.running = False
        self.suggestions = tuple(suggestions or ())
        self.suggestions_open = False
        self.suggestion_index = 0

    def set_status(self, status):
        self.status = str(status)
        self._draw()

    def set_vault_status(self, status):
        self.vault_status = str(status)
        self._draw()

    def set_memory_status(self, status):
        self.memory_status = str(status)
        self._draw()

    def set_model(self, provider=None, model=None):
        parts = [str(p).strip() for p in (provider, model) if p and str(p).strip()]
        self.model_label = " · ".join(parts)
        self._draw()

    def _named_attr(self, name):
        pair = self.color_pairs.get(name)
        return curses.color_pair(pair) if pair else 0

    def _color_attr(self, rgb=None):
        if not self.color_pairs or rgb is None:
            return 0

        red, green, blue = rgb
        if abs(red - green) <= 25 and abs(green - blue) <= 25:
            name = "muted" if red < 220 else "white"
        elif green >= red and green >= blue:
            name = "mint"
        elif blue >= red and blue >= green:
            name = "gold_warm"
        elif red >= blue and green >= blue:
            name = "gold_bright"
        else:
            name = "red"

        return self._named_attr(name)

    def _neutral_attr(self):
        return self._named_attr("ivory") or self._named_attr("white")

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

            if getattr(curses, "COLORS", 8) >= 256:
                definitions = (
                    ("gold_bright", 214),
                    ("gold_warm", 172),
                    ("ivory", 252),
                    ("muted", 244),
                    ("mint", 71),
                    ("cyan", 214),
                    ("white", 255),
                    ("yellow", 214),
                    ("red", 167),
                )
            else:
                definitions = (
                    ("gold_bright", curses.COLOR_YELLOW),
                    ("gold_warm", curses.COLOR_YELLOW),
                    ("ivory", curses.COLOR_WHITE),
                    ("muted", curses.COLOR_WHITE),
                    ("mint", curses.COLOR_GREEN),
                    ("cyan", curses.COLOR_YELLOW),
                    ("white", curses.COLOR_WHITE),
                    ("yellow", curses.COLOR_YELLOW),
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

    def write(self, value="", compact=False):
        """Append output, optionally without a blank separator."""
        raw = str(value)
        if not raw:
            return

        value = ANSI_ESCAPE.sub("", raw)
        if not value:
            return

        if value.startswith("❯ "):
            attr = self._named_attr("white") or self._neutral_attr()
        elif value.startswith(("Waktu respons:", "Token:", "⚙")):
            attr = self._named_attr("muted") or self._neutral_attr()
        else:
            attr = self._color_attr(self._extract_color(raw)) or self._neutral_attr()

        if self.lines and self.lines[-1] and not compact:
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
        """Start a stream with a separate provider label and neutral body."""
        self.write(prefix)
        if prefix and self.lines:
            self.lines.append("")
            self.line_colors.append(0)
            self.scroll_offset = 0
            self._draw()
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
        stream_attr = (
            self.line_colors[-1]
            if self.line_colors else 0
        )
        for part in parts[1:]:
            self.lines.append(part)
            self.line_colors.append(stream_attr)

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

    def _max_scroll_offset(self, width, chat_height):
        total = len(self._wrapped_lines(width))
        return max(0, total - chat_height)

    def _safe_add(self, y, x, value, width, attr=0):
        if width <= 0:
            return

        try:
            self.screen.addnstr(y, x, str(value), width, attr)
        except curses.error:
            pass

    def _filtered_suggestions(self):
        """Filter registered command paths using the current input."""
        if not self.input_buffer.startswith("/"):
            return []
        prefix = self.input_buffer.casefold()
        return [
            item for item in self.suggestions
            if item.casefold().startswith(prefix)
        ]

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
            gold_bright_attr = self._named_attr("gold_bright")
            gold_warm_attr = self._named_attr("gold_warm") or gold_bright_attr
            self._safe_add(
                0, 0, title, len(title),
                curses.A_BOLD | gold_bright_attr,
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
            model_line = (
                f"Model: {self.model_label}"
                if getattr(self, "model_label", "")
                else "Intelligent & Secure AI Provider Gateway"
            )
            self._safe_add(
                1, 0, model_line,
                width - 1, gold_warm_attr,
            )

            red_pair = self.color_pairs.get("red")
            red_attr = curses.color_pair(red_pair) if red_pair else 0
            mint_attr = self._named_attr("mint")
            label_attr = gold_warm_attr
            status_segments = (
                ("Vault: ", label_attr),
                (
                    self.vault_status,
                    mint_attr if self.vault_status == "TERBUKA" else red_attr,
                ),
                ("  |  Smart Memory: ", label_attr),
                (
                    self.memory_status,
                    mint_attr if self.memory_status == "ON" else red_attr,
                ),
            )
            status_x = 0
            for segment, attr in status_segments:
                available = max(0, width - 1 - status_x)
                if not available:
                    break
                visible = segment[:available]
                self._safe_add(2, status_x, visible, len(visible), attr)
                status_x += len(visible)

            self._safe_add(
                3, 0, "─" * (width - 1), width - 1,
                gold_warm_attr,
            )

            input_width = width - 1
            prompt_label = "❯ "
            prompt_indent = " " * len(prompt_label)

            input_lines = (
                textwrap.wrap(
                    self.input_buffer,
                    width=input_width,
                    initial_indent=prompt_label,
                    subsequent_indent=prompt_indent,
                    replace_whitespace=False,
                    drop_whitespace=False,
                    break_long_words=True,
                    break_on_hyphens=False,
                )
                if self.input_buffer else [prompt_label]
            )

            max_prompt_lines = max(1, height - 4)
            visible_input = input_lines[-max_prompt_lines:]
            prompt_top = height - len(visible_input)
            separator_y = prompt_top - 1

            chat_top = 4
            filtered_suggestions = (
                self._filtered_suggestions()
                if self.suggestions_open else []
            )
            panel_count = min(
                5, len(filtered_suggestions), max(0, separator_y - 3)
            )
            panel_top = separator_y - panel_count
            chat_bottom = panel_top - 1 if panel_count else separator_y - 1
            chat_height = max(0, chat_bottom - chat_top + 1)

            if chat_height:
                wrapped = self._wrapped_lines(width - 1)
                max_offset = max(0, len(wrapped) - chat_height)
                self.scroll_offset = min(
                    max(0, self.scroll_offset), max_offset
                )
                end = len(wrapped) - self.scroll_offset
                start = max(0, end - chat_height)
                visible = wrapped[start:end]

                visible_attrs = self._wrapped_colors(width - 1)[start:end]
                for index, line in enumerate(visible):
                    attr = (
                        visible_attrs[index]
                        if index < len(visible_attrs) else 0
                    )
                    if not attr:
                        attr = self._neutral_attr()

                    y = chat_top + index
                    self._safe_add(y, 0, line, width - 1, attr)

                    if line.startswith("❯ "):
                        prompt_attr = (
                            curses.A_BOLD
                            | gold_bright_attr
                        )
                        self._safe_add(y, 0, "❯ ", 2, prompt_attr)

            if panel_count:
                selected = self.suggestion_index % len(filtered_suggestions)
                first = max(
                    0,
                    min(
                        selected - panel_count + 1,
                        len(filtered_suggestions) - panel_count,
                    ),
                )
                for row in range(panel_count):
                    item_index = first + row
                    item = filtered_suggestions[item_index]
                    marker = "> " if item_index == selected else "  "
                    attr = (
                        curses.A_REVERSE | curses.A_BOLD
                        if item_index == selected else 0
                    )
                    self._safe_add(
                        panel_top + row, 0, marker + item,
                        width - 1, attr,
                    )

            self._safe_add(
                separator_y, 0, "─" * (width - 1), width - 1,
                gold_warm_attr,
            )

            prompt_attr = (
                curses.A_BOLD | gold_bright_attr
            )
            neutral_attr = self._neutral_attr()
            for index, line in enumerate(visible_input):
                y = prompt_top + index
                self._safe_add(
                    y, 0, line, width - 1, neutral_attr
                )
                if index == 0:
                    self._safe_add(y, 0, "❯ ", 2, prompt_attr)

            cursor_y = height - 1
            cursor_x = min(width - 1, len(visible_input[-1]))
            try:
                self.screen.move(cursor_y, cursor_x)
            except curses.error:
                pass

            self.screen.refresh()

        except curses.error:
            pass

    def _read_escape_sequence(self):
        """Read an ANSI escape sequence after its initial ESC character."""
        sequence = ""
        set_timeout = getattr(self.screen, "timeout", None)
        if not callable(set_timeout):
            return sequence
        set_timeout(500)
        try:
            while len(sequence) < 16:
                try:
                    key = self.screen.get_wch()
                except curses.error:
                    break
                if not isinstance(key, str):
                    break
                sequence += key
                if len(sequence) > 1 and 0x40 <= ord(sequence[-1]) <= 0x7E:
                    break
        finally:
            if callable(set_timeout):
                set_timeout(-1)
        return sequence

    def _read_bracketed_paste(self):
        """Read a bracketed paste without treating pasted newlines as Enter."""
        end_marker = "\x1b[201~"
        output = []
        pending = ""

        self.screen.timeout(2000)
        try:
            while self.running:
                try:
                    key = self.screen.get_wch()
                except curses.error:
                    # Stop safely if the paste terminator never arrives.
                    break

                if key == curses.KEY_RESIZE:
                    self._draw()
                    continue
                if not isinstance(key, str):
                    continue

                pending += key
                if pending.endswith(end_marker):
                    pending = pending[:-len(end_marker)]
                    output.append(pending)
                    pending = ""
                    break

                # Keep only a possible terminator prefix in pending.
                while pending and not end_marker.startswith(pending):
                    output.append(pending[0])
                    pending = pending[1:]
        finally:
            self.screen.timeout(-1)

        if pending:
            output.append(pending)

        value = "".join(output)
        value = value.replace("\r\n", "\n").replace("\r", "\n")
        value = "".join(
            char for char in value
            if char in ("\n", "\t") or char.isprintable()
        )
        self.input_buffer += value
        self.suggestions_open = self.input_buffer.startswith("/")
        self.suggestion_index = 0

    def _read_input(self):
        self.input_buffer = ""
        self.suggestions_open = False
        self.suggestion_index = 0
        self._draw()

        while self.running:
            try:
                key = self.screen.get_wch()
            except curses.error:
                continue

            if key == curses.KEY_RESIZE:
                self._draw()
                continue

            if key == "\x1b":
                sequence = self._read_escape_sequence()

                if sequence == "[200~":
                    self._read_bracketed_paste()
                    self._draw()
                    continue

                key_map = {
                    "[A": curses.KEY_UP,
                    "OA": curses.KEY_UP,
                    "[B": curses.KEY_DOWN,
                    "OB": curses.KEY_DOWN,
                    "[5~": curses.KEY_PPAGE,
                    "[6~": curses.KEY_NPAGE,
                    "[H": curses.KEY_HOME,
                    "[1~": curses.KEY_HOME,
                    "OH": curses.KEY_HOME,
                    "[F": curses.KEY_END,
                    "[4~": curses.KEY_END,
                    "OF": curses.KEY_END,
                }

                if sequence:
                    key = key_map.get(sequence)
                    if key is None:
                        continue
                else:
                    if self.suggestions_open:
                        self.suggestions_open = False
                        self._draw()
                        continue
                    return None

            if key in ("\n", "\r", curses.KEY_ENTER):
                filtered = (
                    self._filtered_suggestions()
                    if self.suggestions_open else []
                )
                if filtered:
                    selected = self.suggestion_index % len(filtered)
                    self.input_buffer = filtered[selected]
                    self.suggestions_open = False
                    self._draw()
                    continue

                value = self.input_buffer
                self.input_buffer = ""
                self.suggestions_open = False
                self.write(
                    "\x1b[38;2;240;198;106m❯ \x1b[0m"
                    + value
                )
                return value

            if key in (curses.KEY_BACKSPACE, "\b", "\x7f"):
                self.input_buffer = self.input_buffer[:-1]
                self.suggestions_open = self.input_buffer.startswith("/")
                self.suggestion_index = 0
                self._draw()
                continue

            if key in (curses.KEY_UP, curses.KEY_DOWN):
                filtered = (
                    self._filtered_suggestions()
                    if self.suggestions_open else []
                )
                if filtered:
                    if key == curses.KEY_UP:
                        self.suggestion_index = (
                            self.suggestion_index - 1
                        ) % len(filtered)
                    else:
                        self.suggestion_index = (
                            self.suggestion_index + 1
                        ) % len(filtered)
                    self._draw()
                    continue

                if key == curses.KEY_UP:
                    height, width = self.screen.getmaxyx()
                    maximum = self._max_scroll_offset(
                        max(1, width - 1), max(1, height - 4)
                    )
                    self.scroll_offset = min(maximum, self.scroll_offset + 5)
                else:
                    self.scroll_offset = max(0, self.scroll_offset - 5)
                self._draw()
                continue

            if key == curses.KEY_PPAGE:
                height, width = self.screen.getmaxyx()
                maximum = self._max_scroll_offset(
                    max(1, width - 1), max(1, height - 4)
                )
                self.scroll_offset = min(maximum, self.scroll_offset + 5)
                self._draw()
                continue

            if key == curses.KEY_NPAGE:
                self.scroll_offset = max(0, self.scroll_offset - 5)
                self._draw()
                continue

            if key == curses.KEY_HOME:
                height, width = self.screen.getmaxyx()
                self.scroll_offset = self._max_scroll_offset(
                    max(1, width - 1), max(1, height - 4)
                )
                self._draw()
                continue

            if key == curses.KEY_END:
                self.scroll_offset = 0
                self._draw()
                continue


            if isinstance(key, str) and key.isprintable():
                self.input_buffer += key
                self.suggestions_open = self.input_buffer.startswith("/")
                self.suggestion_index = 0
                self._draw()

        return None

    def wait_for_enter(self, prompt="Tekan Enter untuk kembali ke percakapan..."):
        """Keep command output visible until Enter or Escape is pressed."""
        if self.screen is None:
            return

        self.lines.append(prompt)
        self.line_colors.append(0)
        self.scroll_offset = 0
        self._draw()

        try:
            while True:
                try:
                    key = self.screen.get_wch()
                except curses.error:
                    continue

                if key == curses.KEY_RESIZE:
                    self._draw()
                    continue

                if key in ("\n", "\r", curses.KEY_ENTER, "\x1b"):
                    break
        finally:
            if self.lines and self.lines[-1] == prompt:
                self.lines.pop()
                if self.line_colors:
                    self.line_colors.pop()
            self.scroll_offset = 0
            self._draw()

    def _main(self, screen, on_line, should_continue):
        self.screen = screen
        self.running = True

        try:
            curses.curs_set(1)
        except curses.error:
            pass

        paste_disable = None
        try:
            screen.keypad(False)
            screen.timeout(-1)

            paste_enable = curses.tigetstr("BE")
            paste_disable = curses.tigetstr("BD")
            if paste_enable:
                os.write(1, paste_enable)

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
            try:
                if paste_disable:
                    os.write(1, paste_disable)
            finally:
                self.running = False
                self.screen = None

    def suspend_call(self, callback, *args, **kwargs):
        """Temporarily restore the terminal for a non-curses input function."""
        if self.screen is None:
            return callback(*args, **kwargs)

        screen = self.screen
        try:
            curses.def_prog_mode()
            curses.endwin()
            return callback(*args, **kwargs)
        finally:
            try:
                curses.reset_prog_mode()
                screen.refresh()
            except curses.error:
                pass
            self._draw()

    def run(self, on_line, should_continue=lambda: True):
        """Run the curses interface; return after /back, /menu, or Esc."""
        return curses.wrapper(
            self._main, on_line, should_continue
        )
