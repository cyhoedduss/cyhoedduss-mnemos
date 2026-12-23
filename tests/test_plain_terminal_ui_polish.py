from cyhoedduss.plain_terminal_ui import PlainTerminalConversationUI


def test_plain_ui_header_and_ornament_divider(capsys) -> None:
    ui = PlainTerminalConversationUI(
        status="ONLINE",
        vault_status="TERBUKA",
        memory_status="ON",
        agent_status="ON",
        model_label="gemini · gemini-3.1-flash-lite",
        color=False,
    )
    ui.render_header()
    out = capsys.readouterr().out
    assert "CYHOEDDUSS-MNEMOS" in out
    assert "● ONLINE" not in out
    assert "gemini-3.1-flash-lite · online" in out
    assert "Vault: TERBUKA" in out
    assert "Agent: ON" in out


def test_plain_ui_model_only_divider_and_stream(capsys) -> None:
    ui = PlainTerminalConversationUI(
        model_label="gemini · gemini-3.1-flash-lite",
        color=False,
    )
    divider = ui._centered_divider(ui._active_model_short(), dim=True)
    assert "gemini-3.1-flash-lite" in divider
    assert "TERBUKA" not in divider
    assert "gemini ·" not in divider

    ui_color = PlainTerminalConversationUI(
        model_label="gemini · gemini-3.1-flash-lite",
        color=True,
    )
    ui_color.begin_stream("gemini >")
    ui_color.write_stream("Halo Partner")
    ui_color.finish_stream()
    out = capsys.readouterr().out
    assert "▎ gemini" in out
    assert "Halo Partner" in out


def test_plain_ui_clear_and_single_line_hint(monkeypatch, capsys) -> None:
    inputs = iter(["halo partner", "/clear", "/back"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(inputs))
    received = []
    ui = PlainTerminalConversationUI(model_label="gemini · gemini-3.1-flash-lite", color=False)
    ui.run(received.append)
    assert received == ["halo partner"]
    out = capsys.readouterr().out
    assert "CYHOEDDUSS-MNEMOS" in out
    assert "Tab: perintah · /clear · /back" in out


def test_play_diamond_loader_tty_and_non_tty(monkeypatch):
    import io
    import sys
    from cyhoedduss.app import NexusApplication

    app = object.__new__(NexusApplication)
    app.interactive_terminal = True
    app.input_fn = input
    app.color = True
    app._clear_screen = lambda: None
    app.render_header = lambda: None
    app.output = lambda text="": None

    class FakeTTY(io.StringIO):
        def isatty(self):
            return True

    buf = FakeTTY()
    monkeypatch.setattr(sys, "stdout", buf)
    app._play_diamond_loader("Menyiapkan Vault...", duration=0.05, interval=0.01)
    out = buf.getvalue()
    assert "✦" in out
    assert "\033[?25l" in out
    assert "\033[?25h" in out
    assert "Menyiapkan Vault..." in out

    non_tty = io.StringIO()
    monkeypatch.setattr(sys, "stdout", non_tty)
    app._play_diamond_loader("Skip...", duration=0.1, interval=0.01)
    assert non_tty.getvalue() == ""
