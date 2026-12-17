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
    assert "ONLINE" in out
    assert "Vault: TERBUKA" in out
    assert "Agent: ON" in out
    assert "✦ ◈ ✦" in out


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
