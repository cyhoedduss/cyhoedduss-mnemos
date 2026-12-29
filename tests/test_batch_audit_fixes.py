"""Regresi audit: guard /vault remote, suspend_call /brankas, reset _pending_python_exec, error_log."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from cyhoedduss import error_log
from cyhoedduss.app import NexusApplication
from cyhoedduss.commands import CommandProcessor
from cyhoedduss.storage.file_storage import FileStorageManager
from cyhoedduss.telegram_bot.conversation_ui import TelegramConversationUI
from cyhoedduss.web_chat.conversation_ui import WebChatConversationUI


def _plain_app():
    app = object.__new__(NexusApplication)
    out = []
    app.commands = CommandProcessor()
    app.output = lambda *a: out.append(" ".join(map(str, a)))
    app._pending_python_exec = None
    app._pending_images = ()
    app._active_conversation_id = "s1"
    app._active_conversation_provider = "gemini"
    app.selected_provider = "gemini"
    return app, out


def test_vault_interactive_refused_on_remote_ui():
    for ui in (TelegramConversationUI(), WebChatConversationUI()):
        for action in ("init", "unlock", "add", "remove"):
            app, out = _plain_app()
            app._conversation_ui = ui
            app.secret_fn = MagicMock(side_effect=AssertionError("prompt terminal"))
            app.vault = MagicMock()
            app._vault_command(action, "gemini" if action in ("add", "remove") else None)
            assert any("terminal Termux" in line for line in out)


def test_vault_status_still_allowed_on_remote_ui():
    app, out = _plain_app()
    app._conversation_ui = WebChatConversationUI()
    app.vault = SimpleNamespace(state=SimpleNamespace(value="locked"))
    app._vault_command("status")
    assert any("Vault: locked" in line for line in out)


def test_brankas_encrypt_uses_suspend_call_on_local_ui():
    app, out = _plain_app()
    calls = []

    class _LocalUI:
        is_remote = False

        def suspend_call(self, fn, *args, **kwargs):
            calls.append(fn.__name__)
            return fn(*args, **kwargs)

    app._conversation_ui = _LocalUI()
    prompts = []
    app.input_fn = lambda prompt="": (prompts.append(prompt), "0")[1]
    app.secret_fn = MagicMock(side_effect=AssertionError("should cancel"))
    app.handle_line("/brankas encrypt")
    assert calls == ["_run_interactive"]
    assert prompts and "Pilih [1/2]" in prompts[0]
    assert any("Dibatalkan." in line for line in out)


def test_new_session_clears_pending_python_exec():
    app, _ = _plain_app()
    app._pending_python_exec = {"script": "old.py"}
    app._pending_images = (("image/png", "AAA"),)
    app._get_permission_policy = lambda: MagicMock()
    app.handle_line("/new")
    assert app._pending_python_exec is None
    assert app._pending_images == ()


def test_history_delete_active_clears_pending_python_exec():
    app, _ = _plain_app()
    app._pending_python_exec = {"script": "old.py"}
    app._pending_images = (("image/png", "AAA"),)
    app._resolve_session_id = lambda ref: "s1"
    app.session_manager = SimpleNamespace(
        get=lambda sid: {"title": "Sesi 1"},
        delete=lambda sid: True,
        list_sessions=lambda: [],
    )
    app.history_manager = SimpleNamespace()
    app.vault = SimpleNamespace(is_unlocked=True)
    app.history_status = "active"
    app.smart_memory = None
    app._history_command("delete", "s1")
    assert app._pending_python_exec is None
    assert app._pending_images == ()
    assert app._active_conversation_id is None


def test_file_storage_syntax_check_logs_non_syntax_error(tmp_path: Path, monkeypatch):
    logged = []
    monkeypatch.setattr(error_log, "capture_error", lambda exc, source="app": logged.append(source))
    bad = tmp_path / "bad.py"
    bad.write_bytes(b"\xff\xfe\x00\x01")
    res = FileStorageManager._check_python_syntax(bad)
    assert res == {}
    assert "storage.syntax_check_failed" in logged


def test_parse_tool_call_nested_and_large_non_tool_json():
    from cyhoedduss.agent_loop import parse_tool_call

    assert parse_tool_call('wrap {"bad": {"tool_call": {"name": "ping", "arguments": {}}}}') == ("ping", {})
    big = '{"data": ' + ('{"a":1},' * 200) + '{"a":1}}'
    assert parse_tool_call(big) is None


def test_new_session_logs_taint_reset_failure(monkeypatch):
    logged = []
    monkeypatch.setattr(error_log, "capture_error", lambda exc, source="app": logged.append(source))
    app, _ = _plain_app()

    class _BoomTaint:
        def reset_session(self):
            raise RuntimeError("boom")

    app._get_permission_policy = lambda: SimpleNamespace(taint=_BoomTaint())
    app.handle_line("/new")
    assert "permission.taint_reset_failed" in logged
