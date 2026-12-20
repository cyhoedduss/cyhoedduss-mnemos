from io import StringIO
import re

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

from prompt_toolkit.document import Document

from cyhoedduss.hermes_terminal_ui import HermesTerminalUI, SlashCommandCompleter


def test_slash_completer_returns_commands_with_descriptions():
    completer = SlashCommandCompleter(
        commands=("/help", "/status", "/agent on"),
        descriptions={
            "/help": "Tampilkan daftar lengkap perintah",
            "/status": "Cek status koneksi, vault & memori",
        },
    )
    items = list(completer.get_completions(Document("/"), None))
    by_text = {item.text: item.display_meta_text for item in items}
    assert "/help" in by_text
    assert by_text["/help"] == "Tampilkan daftar lengkap perintah"
    assert by_text["/status"] == "Cek status koneksi, vault & memori"
    assert "/agent on" in by_text


def test_hermes_ui_includes_all_command_descriptions():
    buf = StringIO()
    ui = HermesTerminalUI(output=buf)
    assert "/help" in ui.suggestions
    assert "/model select" in ui.suggestions
    assert "/ingat daftar" in ui.suggestions
    assert ui.COMMAND_DESCRIPTIONS["/help"]


def test_activity_uses_plain_thinking_text_without_emoji():
    buf = StringIO()
    ui = HermesTerminalUI(
        status="ONLINE",
        model_label="gemini · gemini-3.5-flash-lite",
        output=buf,
    )
    ui.begin_activity("Memikirkan...")
    try:
        rendered = "".join(text for _, text in ui._get_spinner_fragments())
    finally:
        ui.stop_activity()
    assert "thinking" in rendered.lower()
    # Ensure no kaomoji or emoji spinner characters
    for forbidden in ("⠋", "⠙", "✦", "✧", "☤", "(o_o)", "(•_•)"):
        assert forbidden not in rendered
    # Widget hides cleanly when stopped
    assert ui._get_spinner_fragments() == []


def test_render_header_and_stream_output():
    buf = StringIO()
    ui = HermesTerminalUI(
        status="ONLINE",
        title="CYHOEDDUSS-MNEMOS",
        vault_status="TERBUKA",
        memory_status="ON",
        agent_status="ON",
        model_label="gemini · gemini-3.5-flash-lite",
        output=buf,
    )
    ui.render_header()
    ui.begin_stream("gemini · gemini-3.5-flash-lite")
    ui.write_stream("Halo ")
    ui.write_stream("Partner!")
    ui.finish_stream()
    out = _ANSI_RE.sub("", buf.getvalue())
    assert "CYHOEDDUSS-MNEMOS" in out
    assert "gemini-3.5-flash-lite" in out
    assert "Agent: ON" in out
    assert "Mem: ON" in out
    assert "Vault: TERBUKA" in out
    assert "╭─" in out
    assert "╰─" in out
    assert "Halo Partner!" in out


def test_suspend_call_returns_callback_result():
    buf = StringIO()
    ui = HermesTerminalUI(output=buf)
    assert ui.suspend_call(lambda x, y=2: x + y, 3, y=4) == 7
