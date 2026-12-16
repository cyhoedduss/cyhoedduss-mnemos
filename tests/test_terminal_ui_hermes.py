import time

from cyhoedduss.terminal_ui import CursesConversationUI


class _FakeScreen:
    def __init__(self, keys=None):
        self._keys = list(keys or [])
        self.moved = []

    def getmaxyx(self):
        return (24, 80)

    def erase(self):
        pass

    def addnstr(self, y, x, text, n, attr=0):
        pass

    def move(self, y, x):
        self.moved.append((y, x))

    def refresh(self):
        pass

    def timeout(self, ms):
        pass

    def get_wch(self):
        import curses
        if not self._keys:
            raise curses.error("no input")
        return self._keys.pop(0)


def test_parse_markdown_spans_renders_bold_code_and_list() -> None:
    spans = CursesConversationUI._parse_markdown_spans("1. **Status:** Gagal di `uji/tes.py`")
    assert spans == [
        ("1. ", "bullet"),
        ("Status:", "bold"),
        (" Gagal di ", "text"),
        ("uji/tes.py", "code"),
    ]


def test_hermes_activity_spinner_starts_updates_and_stops_cleanly() -> None:
    ui = CursesConversationUI(agent_status="ON")
    ui.screen = _FakeScreen()
    ui.begin_activity("Memikirkan...")
    time.sleep(0.15)
    ui.update_activity("Tool: web_search")
    assert ui._activity_label == "Tool: web_search"
    ui.stop_activity()
    assert ui._activity_label == ""
    assert ui._activity_thread is None


def test_cursor_editing_ctrl_u_and_history_in_read_input() -> None:
    import curses

    keys = [
        "a", "c",
        curses.KEY_LEFT, "b",  # jadi "abc"
        "\n",
        "\x10",                # Ctrl+P panggil history "abc"
        "\x15",                # Ctrl+U hapus
        "x", "\n",
    ]
    ui = CursesConversationUI()
    ui.screen = _FakeScreen(keys)
    ui.running = True
    first = ui._read_input()
    second = ui._read_input()
    assert first == "abc"
    assert second == "x"
    assert ui.input_history == ["abc", "x"]


def test_key_up_scrolls_instead_of_recalling_slash_history() -> None:
    import curses

    ui = CursesConversationUI(suggestions=("/agent on", "/help"))
    ui.input_history = ["/agent on"]
    ui.lines = [f"baris {i}" for i in range(40)]
    ui.line_colors = [0] * 40
    ui.screen = _FakeScreen([curses.KEY_UP, "\x1b"])
    ui.running = True
    ui._read_input()
    assert ui.scroll_offset == 5
    assert ui.input_buffer == ""
    assert ui.suggestions_open is False


def test_stream_text_smooth_and_command_descriptions() -> None:
    ui = CursesConversationUI(suggestions=("/new", "/vault status", "/brankas encrypt"))
    ui.stream_text_smooth("Halo Partner, teks ini mengalir halus.", prefix="gemini >")
    assert any("Halo Partner, teks ini mengalir halus." in ln for ln in ui.lines)
    assert ui.COMMAND_DESCRIPTIONS["/new"]
    assert ui.COMMAND_DESCRIPTIONS["/brankas encrypt"]


def test_alt_enter_inserts_newline_and_wraps_input() -> None:
    ui = CursesConversationUI()
    keys = [
        "b", "a", "r", "i", "s", "1",
        "\x1b", "\n",
        "b", "a", "r", "i", "s", "2",
        "\n",
    ]
    ui.screen = _FakeScreen(keys)
    ui.running = True
    submitted = ui._read_input()
    assert submitted == "baris1\nbaris2"
    wrapped = CursesConversationUI._wrap_input_lines("baris1\nbaris2\n", 40)
    assert wrapped == ["❯ baris1", "  baris2", "  "]
