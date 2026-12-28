from types import SimpleNamespace

import pytest

from cyhoedduss.app import NexusApplication
from cyhoedduss.commands import CommandProcessor
from cyhoedduss.errors import ValidationError


class FakeVault:
    def __init__(self, unlocked=True):
        self.is_unlocked = unlocked


class FakeConfig:
    def __init__(self):
        self.data = {"smart_memory_auto_save": True}

    def get(self, key, default=None):
        return self.data.get(key, default)

    def update(self, **kwargs):
        self.data.update(kwargs)


class FakeSmartMemory:
    def __init__(self):
        self.items = []
        self.history = {}

    def save_memory(self, content, *, category="general", project_id=None, source_ref=None, target_memory_id=None):
        mid = f"mem_{len(self.items) + 1}"
        item = SimpleNamespace(
            memory_id=mid,
            content=content,
            category=category,
            project_id=project_id,
        )
        self.items.append(item)
        return mid, "created"

    def all_memories(self):
        return list(self.items)

    def has_memory_history(self, memory_id):
        return bool(self.history.get(memory_id))

    def update_memory(self, memory_id, new_content, *, category=None, approved=False):
        for item in self.items:
            if item.memory_id == memory_id:
                self.history.setdefault(memory_id, []).append(item.content)
                item.content = new_content
                return
        raise ValidationError("Memori tidak ditemukan.")

    def restore_memory(self, memory_id):
        hist = self.history.get(memory_id) or []
        if not hist:
            raise ValidationError("Tidak ada versi sebelumnya untuk dipulihkan.")
        prev = hist.pop()
        for item in self.items:
            if item.memory_id == memory_id:
                item.content = prev
                return prev
        raise ValidationError("Memori tidak ditemukan.")

    def delete_memory(self, memory_id, *, approved=False):
        for item in list(self.items):
            if item.memory_id == memory_id:
                self.items.remove(item)
                return True
        return False


def make_app(unlocked=True):
    app = NexusApplication.__new__(NexusApplication)
    app.commands = CommandProcessor()
    app.vault = FakeVault(unlocked)
    app.config = FakeConfig()
    app.smart_memory = FakeSmartMemory()
    app._active_conversation_id = None
    app.output_lines = []
    app.output = app.output_lines.append
    app.input_fn = lambda prompt: "ya"
    return app


def test_ingat_saves_directly_without_approval():
    app = make_app()
    app.handle_line("/ingat preferensi jawaban singkat")

    assert len(app.smart_memory.items) == 1
    assert "mem_1" in app.output_lines[-1]


def test_ingat_list_shows_saved_memories():
    app = make_app()
    app.handle_line("/ingat catatan proyek")
    app.handle_line("/ingat daftar")

    assert any("catatan proyek" in line for line in app.output_lines)


def test_ingat_edit_restore_and_delete():
    app = make_app()
    app.handle_line("/ingat keputusan proyek awal")
    app.handle_line("/ingat edit 1 keputusan proyek baru")
    assert app.smart_memory.items[0].content == "keputusan proyek baru"
    assert app.smart_memory.has_memory_history("mem_1") is True

    app.handle_line("/ingat pulihkan 1")
    assert app.smart_memory.items[0].content == "keputusan proyek awal"

    app.handle_line("/ingat hapus 1")
    assert app.smart_memory.items == []


def test_ingat_hapus_semua_with_confirmation():
    app = make_app()
    app.handle_line("/ingat catatan satu")
    app.handle_line("/ingat catatan dua")
    app.handle_line("/ingat hapus semua")
    assert app.smart_memory.items == []


def test_ingat_toggle_auto_save():
    app = make_app()
    app.handle_line("/ingat off")
    assert app.config.get("smart_memory_auto_save") is False
    app.handle_line("/ingat on")
    assert app.config.get("smart_memory_auto_save") is True


def test_ingat_requires_unlocked_vault():
    app = make_app(unlocked=False)
    with pytest.raises(ValidationError):
        app.handle_line("/ingat catatan")
    assert app.smart_memory.items == []


def test_ingat_requires_available_smart_memory():
    app = make_app()
    app.smart_memory = None
    with pytest.raises(ValidationError):
        app.handle_line("/ingat catatan")


def test_ingat_unknown_memory_edit_is_rejected():
    app = make_app()
    with pytest.raises(ValidationError):
        app.handle_line("/ingat hapus 99")
