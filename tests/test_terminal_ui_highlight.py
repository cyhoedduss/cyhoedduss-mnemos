from cyhoedduss.terminal_ui import CursesConversationUI


def test_parse_bracketed_number_highlighted():
    spans = CursesConversationUI._parse_markdown_spans("[1] berita teknologi hari ini (Aktif)")
    assert spans[0] == ("[1] ", "bullet")
    assert spans[1][0].startswith("berita")


def test_parse_kv_label_highlighted_and_urls_safe():
    spans = CursesConversationUI._parse_markdown_spans("Kredensial Provider AI     : aihorde, gemini")
    assert spans[0] == ("Kredensial Provider AI     :", "bullet")
    assert "aihorde" in spans[1][0]

    spans2 = CursesConversationUI._parse_markdown_spans("Mode Agent Tool Loop: ON")
    assert spans2[0] == ("Mode Agent Tool Loop:", "bullet")

    spans_url = CursesConversationUI._parse_markdown_spans("https://example.com/path")
    assert spans_url[0][1] == "text"

    spans_time = CursesConversationUI._parse_markdown_spans("18 Des 01:04 selesai")
    assert spans_time[0][1] == "text"
