import pytest

from cyhoedduss.terminal_ui import CursesConversationUI


def test_write_adds_application_output():
    ui = CursesConversationUI()

    ui.write("Pesan pertama")
    ui.write("Pesan kedua")

    assert ui.lines == ["Pesan pertama", "", "Pesan kedua"]


def test_stream_chunks_append_to_same_response():
    ui = CursesConversationUI()

    ui.write("Pertanyaan")
    ui.write_stream("Halo ")
    ui.write_stream("dunia")

    assert ui.lines == ["Pertanyaan", "Halo dunia"]


def test_stream_newline_creates_new_line():
    ui = CursesConversationUI()

    ui.write_stream("Baris pertama\nBaris kedua")

    assert ui.lines == ["Baris pertama", "Baris kedua"]


def test_finish_stream_allows_next_response():
    ui = CursesConversationUI()

    ui.write_stream("Respons pertama")
    ui.finish_stream()
    ui.write_stream("Respons kedua")

    assert ui.lines == [
        "Respons pertama",
        "Respons kedua",
    ]


def test_write_removes_ansi_escape_sequences():
    ui = CursesConversationUI()

    ui.write("\033[32mTeks hijau\033[0m")

    assert ui.lines == ["Teks hijau"]


def test_stream_removes_ansi_escape_sequences():
    ui = CursesConversationUI()

    ui.write_stream("\033[36mJawaban\033[0m")

    assert ui.lines == ["Jawaban"]


def test_status_can_be_updated():
    ui = CursesConversationUI()

    ui.set_status("ONLINE")

    assert ui.status == "ONLINE"


def test_long_lines_are_wrapped_to_width():
    ui = CursesConversationUI()
    ui.lines = ["A" * 45, "Baris pendek"]

    wrapped = ui._wrapped_lines(20)

    assert len(wrapped) == 4
    assert all(len(line) <= 20 for line in wrapped)


def test_empty_line_is_preserved_when_wrapping():
    ui = CursesConversationUI()
    ui.lines = ["Baris pertama", "", "Baris ketiga"]

    assert ui._wrapped_lines(20) == [
        "Baris pertama",
        "",
        "Baris ketiga",
    ]



def test_write_splits_embedded_newlines():
    ui = CursesConversationUI()

    ui.write("Baris pertama\nBaris kedua")

    assert ui.lines == ["Baris pertama", "Baris kedua"]



def test_write_ignores_empty_output():
    ui = CursesConversationUI()

    ui.write("Pesan pertama")
    ui.write("")
    ui.write("Pesan kedua")

    assert ui.lines == [
        "Pesan pertama",
        "",
        "Pesan kedua",
    ]


def test_wait_for_enter_removes_temporary_prompt():
    ui = CursesConversationUI()
    ui.lines = ["Hasil HISTORY"]
    ui.line_colors = [0]

    class FakeScreen:
        def get_wch(self):
            return "\n"

    ui.screen = FakeScreen()
    ui._draw = lambda: None

    ui.wait_for_enter()

    assert ui.lines == ["Hasil HISTORY"]
    assert ui.line_colors == [0]


def test_suggestions_filter_by_current_input():
    ui = CursesConversationUI(
        suggestions=("/help", "/provider list", "/provider select")
    )
    ui.input_buffer = "/pro"
    assert ui._filtered_suggestions() == [
        "/provider list", "/provider select"
    ]


def test_enter_completes_suggestion_before_returning_input():
    import curses

    class FakeScreen:
        def __init__(self):
            self.keys = iter(["/", "p", curses.KEY_DOWN, "\n", "\n"])

        def get_wch(self):
            return next(self.keys)

    ui = CursesConversationUI(
        suggestions=("/provider list", "/provider select")
    )
    ui.screen = FakeScreen()
    ui.running = True
    ui._draw = lambda: None
    assert ui._read_input() == "/provider select"


def test_escape_closes_suggestions_without_cancelling_input():
    class FakeScreen:
        def __init__(self):
            self.keys = iter(["/", "\x1b", "\n"])

        def get_wch(self):
            return next(self.keys)

    ui = CursesConversationUI(suggestions=("/help",))
    ui.screen = FakeScreen()
    ui.running = True
    ui._draw = lambda: None
    assert ui._read_input() == "/"


def test_default_title_and_set_model():
    ui = CursesConversationUI()
    assert ui.title == "CYHOEDDUSS-MNEMOS"
    ui.set_model("gemini", "gemini-3.5-flash-lite")
    assert ui.model_label == "gemini · gemini-3.5-flash-lite"
