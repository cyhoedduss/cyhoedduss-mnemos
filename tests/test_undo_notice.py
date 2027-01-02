from cyhoedduss.app import NexusApplication
from cyhoedduss.telegram_bot.conversation_ui import TelegramConversationUI


class FakeStorage:
    def __init__(self):
        self.entries = [{"undo_id": "lama", "path": "lama.txt"}]

    def undo_ids(self):
        return {e["undo_id"] for e in self.entries}

    def peek_last_undo(self):
        return self.entries[-1] if self.entries else None


def make_app(action, ui=None):
    app = NexusApplication.__new__(NexusApplication)
    app.file_storage = FakeStorage()
    app._conversation_ui = ui
    app.lines = []
    app.output = app.lines.append
    app._dispatch_line = lambda line: action(app.file_storage)
    return app


def add_entry(storage):
    storage.entries.append({"undo_id": "baru", "path": "baru.txt"})


def test_new_change_offers_undo():
    app = make_app(add_entry)
    app.handle_line("tulis file")
    assert app.lines == ["Tersimpan · ketik /undo untuk batal (baru.txt)"]


def test_no_change_or_undo_stays_quiet():
    for action in (lambda s: None, lambda s: s.entries.pop()):
        app = make_app(action)
        app.handle_line("halo")
        assert app.lines == []


def test_telegram_ui_keeps_undo_id_for_reply():
    ui = TelegramConversationUI()
    app = make_app(add_entry, ui)
    app.handle_line("tulis file")
    assert ui.take_undo_id() == "baru"
    assert ui.take_undo_id() == ""
