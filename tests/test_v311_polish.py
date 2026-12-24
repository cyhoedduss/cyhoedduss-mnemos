from cyhoedduss.telegram_bot.conversation_ui import TelegramConversationUI


def test_expired_confirm_is_not_reported_as_denied():
    ui = TelegramConversationUI()
    ui.set_confirm_handler(lambda *a, **k: None)
    assert ui.confirm("trash_storage_file") is None
    text = str(ui.drain_messages())
    assert "Kedaluwarsa" in text and "Ditolak" not in text


def test_ctrl_c_hint_hidden_on_telegram():
    ui = TelegramConversationUI()
    ui.begin_activity("Agent berpikir... (Ctrl+C: stop)")
    assert ui.peek_activity() == "Agent berpikir..."
