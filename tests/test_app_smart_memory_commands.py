from types import SimpleNamespace

import pytest

from cyhoedduss.app import NexusApplication
from cyhoedduss.commands import CommandProcessor
from cyhoedduss.errors import ValidationError
from cyhoedduss_smart_memory.errors import NotFoundError


class FakeVault:
    def __init__(self, unlocked=True):
        self.is_unlocked = unlocked


class FakeSmartMemory:
    def __init__(self):
        self.pending = []
        self.saved = []
        self.rejected = []

    def propose_memory(self, content):
        candidate = SimpleNamespace(
            candidate_id="cand_test123",
            content=content,
            category="general",
        )
        self.pending.append(candidate)
        return candidate

    def pending_candidates(self):
        return tuple(self.pending)

    def approve_memory(self, candidate_id):
        for candidate in self.pending:
            if candidate.candidate_id == candidate_id:
                self.pending.remove(candidate)
                self.saved.append(candidate)
                return "mem_test123"
        raise NotFoundError("Pending candidate not found")

    def reject_memory(self, candidate_id):
        for candidate in self.pending:
            if candidate.candidate_id == candidate_id:
                self.pending.remove(candidate)
                self.rejected.append(candidate)
                return True
        return False


def make_app(unlocked=True):
    app = NexusApplication.__new__(NexusApplication)
    app.commands = CommandProcessor()
    app.vault = FakeVault(unlocked)
    app.smart_memory = FakeSmartMemory()
    app.output_lines = []
    app.output = app.output_lines.append
    return app


def test_ingat_creates_candidate_without_approval():
    app = make_app()
    app.handle_line("/ingat preferensi jawaban singkat")

    assert len(app.smart_memory.pending) == 1
    assert app.smart_memory.saved == []
    assert "cand_test123" in app.output_lines[-1]


def test_ingat_list_shows_pending_candidate():
    app = make_app()
    app.handle_line("/ingat catatan proyek")
    app.handle_line("/ingat daftar")

    assert any("catatan proyek" in line for line in app.output_lines)


def test_ingat_approval_persists_candidate():
    app = make_app()
    app.handle_line("/ingat keputusan proyek")
    app.handle_line("/ingat setujui cand_test123")

    assert app.smart_memory.pending == []
    assert len(app.smart_memory.saved) == 1
    assert "mem_test123" in app.output_lines[-1]


def test_ingat_rejection_discards_candidate():
    app = make_app()
    app.handle_line("/ingat catatan sementara")
    app.handle_line("/ingat tolak cand_test123")

    assert app.smart_memory.pending == []
    assert len(app.smart_memory.rejected) == 1


def test_ingat_requires_unlocked_vault():
    app = make_app(unlocked=False)

    with pytest.raises(ValidationError):
        app.handle_line("/ingat catatan")

    assert app.smart_memory.pending == []


def test_ingat_requires_available_smart_memory():
    app = make_app()
    app.smart_memory = None

    with pytest.raises(ValidationError):
        app.handle_line("/ingat catatan")


def test_ingat_unknown_candidate_is_rejected():
    app = make_app()

    with pytest.raises(ValidationError):
        app.handle_line("/ingat setujui cand_unknown")


def test_ingat_unknown_candidate_does_not_end_conversation():
    app = make_app()
    app.running = True
    app.selected_provider = "test"
    app.selected_model = "test"
    app.interactive_terminal = False
    app.color = False
    lines = iter(("/ingat setujui cand_unknown", "/back"))
    app.input_fn = lambda prompt: next(lines)
    app._clear_screen = lambda: None
    app.render_header = lambda: None

    app._conversation()

    assert app.running is True
    assert app._conversation_active is False
    assert any(
        "Kandidat tidak ditemukan atau sudah diproses." in line
        for line in app.output_lines
    )
