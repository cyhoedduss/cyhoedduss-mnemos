import pytest

from cyhoedduss_smart_memory import (
    SmartMemory,
    ValidationError,
    ApprovalRequiredError,
)

PASS = "correct horse battery staple"


def make(tmp_path):
    return SmartMemory(tmp_path / "memory.db", PASS)


def test_approved_memory_is_encrypted_and_recallable(tmp_path):
    database = tmp_path / "memory.db"
    sm = SmartMemory(database, PASS)

    sm.save_memory(
        "CYHOEDDUSS uses encrypted local memory",
        category="project",
    )
    sm.close()

    assert b"encrypted local memory" not in database.read_bytes()

    reopened = SmartMemory(database, PASS)
    results = reopened.retrieve("encrypted local memory")

    assert results
    assert results[0]["content"] == (
        "CYHOEDDUSS uses encrypted local memory"
    )

    reopened.close()


def test_project_memory_isolation(tmp_path):
    sm = make(tmp_path)
    project_a = sm.create_project("Project A", "First project")
    project_b = sm.create_project("Project B", "Second project")

    sm.save_memory(
        "Project A uses encrypted local storage",
        project_id=project_a,
    )

    assert len(sm.memories(project_id=project_a)) == 1
    assert sm.memories(project_id=project_b) == []
    assert sm.retrieve(
        "encrypted local storage",
        project_id=project_b,
    ) == []

    results = sm.retrieve(
        "encrypted local storage",
        project_id=project_a,
    )
    assert results
    assert results[0]["content"] == (
        "Project A uses encrypted local storage"
    )

    sm.close()


def test_secret_like_content_is_rejected(tmp_path):
    sm = make(tmp_path)

    with pytest.raises(ValidationError):
        sm.save_memory("api_key=abcdef123")

    assert sm.memories() == []

    sm.close()


def test_update_and_delete_require_explicit_approval(tmp_path):
    sm = make(tmp_path)

    memory_id, _ = sm.save_memory("Initial approved value")

    with pytest.raises(ApprovalRequiredError):
        sm.update_memory(memory_id, "Changed value")

    sm.update_memory(
        memory_id,
        "Changed value",
        approved=True,
    )
    assert sm.store.get(memory_id)["payload"]["history"][0]["content"] == (
        "Initial approved value"
    )

    with pytest.raises(ApprovalRequiredError):
        sm.delete_memory(memory_id)

    assert sm.delete_memory(memory_id, approved=True)
    assert sm.memories() == []

    sm.close()
