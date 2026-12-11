from types import SimpleNamespace

import pytest

from cyhoedduss.app import NexusApplication
from cyhoedduss.errors import ValidationError
from cyhoedduss_smart_memory import SmartMemory


PASS = "correct horse battery staple"


def make_memory(tmp_path):
    return SmartMemory(tmp_path / "manager-test.db", PASS)


def test_all_memories_includes_global_and_project_memory(tmp_path):
    sm = make_memory(tmp_path)
    try:
        project_id = sm.create_project("Project A", "Manager test")

        global_candidate = sm.propose_memory(
            "Global memory for manager",
            category="preference",
        )
        project_candidate = sm.propose_memory(
            "Project-specific memory for manager",
            project_id=project_id,
            category="project",
        )

        sm.approve_memory(global_candidate.candidate_id)
        sm.approve_memory(project_candidate.candidate_id)

        all_records = sm.all_memories()

        assert len(all_records) == 2
        assert {item.content for item in all_records} == {
            "Global memory for manager",
            "Project-specific memory for manager",
        }

        # Perilaku API lama harus tetap global-only.
        assert len(sm.memories()) == 1
        assert sm.memories()[0].content == "Global memory for manager"
    finally:
        sm.close()


def test_all_memories_searches_content_category_and_id(tmp_path):
    sm = make_memory(tmp_path)
    try:
        candidate = sm.propose_memory(
            "User prefers concise explanations",
            category="preference",
        )
        memory_id = sm.approve_memory(candidate.candidate_id)

        assert len(sm.all_memories(search="CONCISE")) == 1
        assert len(sm.all_memories(search="PREFERENCE")) == 1
        assert len(sm.all_memories(search=memory_id)) == 1
        assert sm.all_memories(search="not-found") == []
    finally:
        sm.close()


class FakeVault:
    def __init__(self, unlocked=True):
        self.is_unlocked = unlocked


class FakeManagerMemory:
    def __init__(self):
        self.records = [
            SimpleNamespace(
                memory_id="mem_test123",
                content="Isi memory awal",
                category="preference",
                project_id=None,
            )
        ]
        self.updated = []
        self.deleted = []

    def all_memories(self, search=None):
        records = list(self.records)
        if search:
            query = search.casefold()
            records = [
                item for item in records
                if query in item.memory_id.casefold()
                or query in item.content.casefold()
                or query in item.category.casefold()
                or query in (item.project_id or "").casefold()
            ]
        return records

    def update_memory(self, memory_id, content, *, approved=False):
        self.updated.append((memory_id, content, approved))

    def delete_memory(self, memory_id, *, approved=False):
        self.deleted.append((memory_id, approved))
        self.records = [
            item for item in self.records
            if item.memory_id != memory_id
        ]
        return True


def make_app(inputs=(), unlocked=True):
    app = NexusApplication.__new__(NexusApplication)
    app.vault = FakeVault(unlocked)
    app.smart_memory = FakeManagerMemory()
    app.output_lines = []
    app.output = app.output_lines.append
    values = iter(inputs)
    app.input_fn = lambda prompt: next(values)
    app.running = True
    app._refresh_menu_screen = lambda: None
    app._pause_menu_result = lambda: None
    return app


def test_manager_list_shows_full_memory_and_searches():
    app = make_app(inputs=("memory awal",))
    app._memory_manager_list()

    assert any("Isi memory awal" in line for line in app.output_lines)
    assert any("mem_test123" in line for line in app.output_lines)


def test_manager_edit_requires_confirmation():
    app = make_app(inputs=("mem_test123", "1", "Isi memory baru", "YA"))
    app._memory_manager_edit()

    assert app.smart_memory.updated == [
        ("mem_test123", "Isi memory baru", True)
    ]
    assert app.smart_memory.deleted == []


def test_manager_edit_cancel_does_not_change_memory():
    app = make_app(inputs=("mem_test123", "1", "Isi baru", "TIDAK"))
    app._memory_manager_edit()

    assert app.smart_memory.updated == []
    assert app.smart_memory.deleted == []
    assert any("dibatalkan" in line for line in app.output_lines)


def test_manager_delete_requires_explicit_confirmation():
    app = make_app(inputs=("mem_test123", "2", "HAPUS"))
    app._memory_manager_edit()

    assert app.smart_memory.deleted == [("mem_test123", True)]
    assert app.smart_memory.updated == []


def test_manager_delete_cancel_does_not_delete_memory():
    app = make_app(inputs=("mem_test123", "2", "TIDAK"))
    app._memory_manager_edit()

    assert app.smart_memory.deleted == []
    assert app.smart_memory.updated == []
    assert len(app.smart_memory.records) == 1


def test_manager_requires_unlocked_vault():
    app = make_app(unlocked=False)

    with pytest.raises(ValidationError):
        app._memory_manager_list()

    assert app.smart_memory.records
