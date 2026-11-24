from cyhoedduss.errors import MemoryError
from cyhoedduss.models import MemoryItem
from cyhoedduss.memory.manager import MemoryManager
import pytest


def test_memory_crud():
    manager = MemoryManager()
    item = manager.add(MemoryItem("Python project"))

    assert manager.get(item.id).content == "Python project"

    manager.update(item.id, "CYHOEDDUSS project")
    assert manager.get(item.id).content == "CYHOEDDUSS project"

    manager.delete(item.id)
    assert manager.list_all() == []


def test_memory_disabled_by_default():
    manager = MemoryManager()
    manager.add(MemoryItem("Python project"))

    assert manager.enabled is False
    assert manager.retrieve("Python") == []


def test_memory_retrieval():
    manager = MemoryManager()
    manager.add(MemoryItem("Python project"))
    manager.set_enabled(True)

    assert len(manager.retrieve("python")) == 1
    assert manager.retrieve("unrelated") == []


def test_invalid_memory_update_preserves_data():
    manager = MemoryManager()
    item = manager.add(MemoryItem("Original memory"))

    with pytest.raises(MemoryError):
        manager.update(item.id, "")

    assert item.content == "Original memory"


def test_memory_manager_uses_defensive_copies():
    manager = MemoryManager()
    original = MemoryItem("Original memory")

    added = manager.add(original)
    original.content = "Changed on input object"
    added.content = "Changed on returned object"

    stored = manager.get(added.id)
    assert stored.content == "Original memory"

    stored.content = "Changed on get result"
    listed = manager.list_all()
    listed[0].content = "Changed on list result"

    manager.set_enabled(True)
    retrieved = manager.retrieve("Original")
    retrieved[0].content = "Changed on retrieve result"

    assert manager.get(added.id).content == "Original memory"


def test_memory_update_changes_internal_object_and_returns_copy():
    manager = MemoryManager()
    item = manager.add(MemoryItem("Original memory"))

    updated = manager.update(item.id, "Updated memory")
    updated.content = "Changed externally"

    assert manager.get(item.id).content == "Updated memory"
