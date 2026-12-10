import pytest

from cyhoedduss.commands import Command, CommandProcessor
from cyhoedduss.config import ConfigManager
from cyhoedduss.errors import ConfigError, ValidationError
from cyhoedduss.plain_terminal_ui import (
    PlainTerminalConversationUI,
)


def test_conversation_ui_defaults_to_plain(tmp_path):
    manager = ConfigManager(tmp_path / "config.json")
    assert manager.load()["conversation_ui"] == "plain"


def test_conversation_ui_setting_saves_and_reloads(tmp_path):
    path = tmp_path / "config.json"
    manager = ConfigManager(path)
    manager.load()
    manager.update(conversation_ui="curses")

    assert ConfigManager(path).load()["conversation_ui"] == "curses"


def test_invalid_conversation_ui_rejected(tmp_path):
    manager = ConfigManager(tmp_path / "config.json")
    manager.load()

    with pytest.raises(ConfigError):
        manager.update(conversation_ui="unknown")


@pytest.mark.parametrize("name", ["plain", "curses"])
def test_parse_ui_command(name):
    assert CommandProcessor().parse(f"/ui {name}") == Command("ui", (name,))


def test_invalid_ui_command_rejected():
    with pytest.raises(ValidationError):
        CommandProcessor().parse("/ui unknown")


def test_ui_commands_are_in_completion():
    commands = CommandProcessor().completion_commands()
    assert "/ui plain" in commands
    assert "/ui curses" in commands


def test_plain_ui_streaming(monkeypatch, capsys):
    ui = PlainTerminalConversationUI(color=False)
    ui.begin_stream("Provider ")
    ui.write_stream("Halo")
    ui.write_stream(" dunia")
    ui.finish_stream()

    assert capsys.readouterr().out == "Provider Halo dunia\n"


def test_plain_ui_run_returns_on_back(monkeypatch):
    lines = iter(["/back"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(lines))

    called = []
    PlainTerminalConversationUI(color=False).run(called.append)

    assert called == []


def test_plain_ui_run_processes_messages(monkeypatch):
    lines = iter(["Halo", "/back"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(lines))

    received = []
    PlainTerminalConversationUI(color=False).run(received.append)

    assert received == ["Halo"]


def test_plain_ui_suspend_call():
    ui = PlainTerminalConversationUI(color=False)
    assert ui.suspend_call(lambda value: value + 1, 4) == 5


def test_plain_ui_filters_command_suggestions():
    ui = PlainTerminalConversationUI(
        suggestions=["/help", "/history", "/ingat", "/ui plain", "/ui curses"]
    )

    assert ui._filtered_suggestions("/") == [
        "/help", "/history", "/ingat", "/ui plain", "/ui curses"
    ]
    assert ui._filtered_suggestions("/ui") == ["/ui plain", "/ui curses"]
    assert ui._filtered_suggestions("/ui p") == ["/ui plain"]
    assert ui._filtered_suggestions("Halo") == []


def test_plain_ui_suggestion_filter_is_case_insensitive():
    ui = PlainTerminalConversationUI(suggestions=["/History", "/Help"])

    assert ui._filtered_suggestions("/h") == ["/History", "/Help"]


def test_plain_ui_keeps_all_command_suggestions_available():
    ui = PlainTerminalConversationUI(
        suggestions=[f"/command{i}" for i in range(8)]
    )

    assert len(ui._filtered_suggestions("/")) == 8
