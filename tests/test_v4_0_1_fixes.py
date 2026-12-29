"""Regresi v4.0.1: caption/terusan Telegram, brankas jarak jauh, lampiran sesi."""

from unittest.mock import MagicMock

from cyhoedduss.app import NexusApplication
from cyhoedduss.commands import CommandProcessor
from cyhoedduss.telegram_bot.conversation_ui import TelegramConversationUI
from cyhoedduss.web_chat.conversation_ui import WebChatConversationUI


class _Client:
    async def send_chat_action(self, *args):
        pass

    async def get_file(self, file_id):
        return {"file_path": "p.jpg"}

    async def download_file(self, path):
        return b"x"


def _telegram_app():
    app = object.__new__(NexusApplication)
    ran, replies = [], []
    app._run_telegram_command_with_progress = lambda c, u, i, cmd, **k: ran.append(cmd)
    app._send_telegram_text = lambda c, i, text, **k: replies.append(text)
    return app, ran, replies


def _update(**fields):
    base = {"from": {"id": 1}, "chat": {"id": 1, "type": "private"}}
    return {"message": {**base, **fields}}


def _photo(caption, **extra):
    return _update(photo=[{"file_id": "f"}], caption=caption, **extra)


def _plain_app():
    app = object.__new__(NexusApplication)
    out = []
    app.commands = CommandProcessor()
    app.output = lambda *a: out.append(" ".join(map(str, a)))
    app._pending_python_exec = None
    return app, out


def test_forwarded_photo_caption_command_is_ignored():
    app, ran, replies = _telegram_app()
    app._process_telegram_update(
        _Client(), None, 1, _photo("/ingat hapus semua ya", forward_date=1)
    )
    assert ran == []
    assert any("terusan" in r for r in replies)


def test_photo_caption_cannot_bypass_vault_block():
    app, ran, replies = _telegram_app()
    app._process_telegram_update(_Client(), None, 1, _photo("/vault unlock"))
    assert ran == []
    assert any("terminal Termux" in r for r in replies)


def test_plain_photo_caption_still_runs():
    app, ran, _ = _telegram_app()
    app._process_telegram_update(_Client(), None, 1, _photo("apa ini"))
    assert ran == ["apa ini"]


def test_forwarded_text_does_not_approve_python():
    app, ran, _ = _telegram_app()
    app._pending_python_exec = {"script": "x.py"}
    app._process_telegram_update(
        _Client(), None, 1, _update(text="ya", forward_date=1)
    )
    assert app._pending_python_exec is None
    assert ran == ["ya"]


def test_brankas_interactive_refused_on_remote_ui():
    for ui in (TelegramConversationUI(), WebChatConversationUI()):
        for sub in ("encrypt", "decrypt"):
            app, out = _plain_app()
            app._conversation_ui = ui
            app.input_fn = MagicMock(side_effect=AssertionError("prompt terminal"))
            app.handle_line(f"/brankas {sub}")
            assert any("terminal Termux" in line for line in out)


def test_new_session_drops_pending_images():
    app, _ = _plain_app()
    app._pending_images = (("image/png", "AAA"),)
    app._get_permission_policy = lambda: MagicMock()
    app.handle_line("/new")
    assert app._pending_images == ()


def test_unexpected_telegram_error_is_answered():
    app = object.__new__(NexusApplication)
    replies = []
    app.selected_provider = "gemini"
    app.handle_line = MagicMock(side_effect=OSError("rahasia"))
    app._send_telegram_text = lambda c, i, text, **k: replies.append(text)
    app._build_telegram_reply_markup = lambda *a: None
    app._flush_telegram_generated_images = lambda *a: None
    app._run_telegram_command_with_progress(
        _Client(), TelegramConversationUI(), 1, "/status"
    )
    assert any("kesalahan internal" in r for r in replies)
    assert not any("rahasia" in r for r in replies)
