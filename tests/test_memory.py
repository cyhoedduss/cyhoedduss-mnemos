from datetime import datetime, timezone
from cyhoedduss.errors import MemoryError, ValidationError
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


@pytest.mark.parametrize("value", [1, "true", None, [], 0])
def test_set_enabled_requires_exact_boolean(value):
    manager = MemoryManager()
    with pytest.raises(MemoryError):
        manager.set_enabled(value)
    assert manager.enabled is False


@pytest.mark.parametrize("value", [123, None, "Bad\x00Keyword", "\ud800"])
def test_retrieve_rejects_invalid_keyword(value):
    manager = MemoryManager()
    manager.set_enabled(True)
    with pytest.raises(MemoryError):
        manager.retrieve(value)


def test_memory_manager_revalidates_mutated_input():
    manager = MemoryManager()
    item = MemoryItem("Valid memory")
    item.content = "Bad\x00Memory"

    with pytest.raises(MemoryError):
        manager.add(item)


@pytest.mark.parametrize("value", [123, "Bad\x00Memory", "\ud800", ""])
def test_memory_update_rejects_invalid_content_without_mutation(value):
    manager = MemoryManager()
    item = manager.add(MemoryItem("Original memory"))

    with pytest.raises(MemoryError):
        manager.update(item.id, value)

    assert manager.get(item.id).content == "Original memory"


@pytest.mark.parametrize(
    "field,value",
    [
        ("created_at", None),
        ("created_at", "2026-11-25T00:00:00Z"),
        ("created_at", datetime(2026, 1, 1)),
        ("updated_at", 123),
        ("updated_at", datetime(2026, 1, 1)),
        ("updated_at", None),
    ],
)
def test_memory_rejects_invalid_timestamps(field, value):
    values = {
        "content": "Valid memory",
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }
    values[field] = value
    with pytest.raises(ValidationError):
        MemoryItem(**values)


def test_memory_accepts_timezone_aware_timestamps():
    timestamp = datetime.now(timezone.utc)
    item = MemoryItem(
        content="Valid memory",
        created_at=timestamp,
        updated_at=timestamp,
    )
    assert item.created_at is timestamp
    assert item.updated_at is timestamp
