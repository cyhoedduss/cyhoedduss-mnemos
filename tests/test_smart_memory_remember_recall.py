import pytest

from cyhoedduss_smart_memory import (
    SmartMemory,
    ValidationError,
    ApprovalRequiredError,
)

PASS = "correct horse battery staple"


def make(tmp_path):
    return SmartMemory(tmp_path / "memory.db", PASS)


def test_candidate_requires_approval_before_persistence(tmp_path):
    sm = make(tmp_path)

    candidate = sm.propose_memory(
        "User prefers concise technical explanations",
        category="preference",
    )

    assert sm.memories() == []
    assert len(sm.pending_candidates()) == 1

    memory_id = sm.approve_memory(candidate.candidate_id)

    assert memory_id
    assert sm.pending_candidates() == ()
    assert len(sm.memories()) == 1
    assert sm.memories()[0].content == (
        "User prefers concise technical explanations"
    )
    sm.close()


def test_rejected_candidate_is_not_persisted(tmp_path):
    sm = make(tmp_path)

    candidate = sm.propose_memory("Temporary candidate")

    assert sm.reject_memory(candidate.candidate_id)
    assert sm.pending_candidates() == ()
    assert sm.memories() == []

    sm.close()


def test_pending_candidate_disappears_after_restart(tmp_path):
    sm = make(tmp_path)
    sm.propose_memory("Temporary unapproved candidate")
    sm.close()

    reopened = make(tmp_path)

    assert reopened.pending_candidates() == ()
    assert reopened.memories() == []

    reopened.close()


def test_approved_memory_is_encrypted_and_recallable(tmp_path):
    database = tmp_path / "memory.db"
    sm = SmartMemory(database, PASS)

    candidate = sm.propose_memory(
        "CYHOEDDUSS uses encrypted local memory",
        category="project",
    )
    sm.approve_memory(candidate.candidate_id)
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

    candidate = sm.propose_memory(
        "Project A uses encrypted local storage",
        project_id=project_a,
    )
    sm.approve_memory(candidate.candidate_id)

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


def test_candidate_survives_approval_storage_failure(tmp_path, monkeypatch):
    sm = make(tmp_path)
    candidate = sm.propose_memory(
        "User prefers clear project documentation",
        category="preference",
    )

    original_put = sm.store.put

    def fail_put(*args, **kwargs):
        raise OSError("simulated storage failure")

    monkeypatch.setattr(sm.store, "put", fail_put)

    with pytest.raises(OSError):
        sm.approve_memory(candidate.candidate_id)

    assert len(sm.pending_candidates()) == 1
    assert sm.memories() == []

    monkeypatch.setattr(sm.store, "put", original_put)
    memory_id = sm.approve_memory(candidate.candidate_id)

    assert memory_id
    assert sm.pending_candidates() == ()
    assert len(sm.memories()) == 1

    sm.close()


def test_detector_is_review_only_and_ignores_assistant(tmp_path):
    sm = make(tmp_path)

    candidates = sm.detect_memory_candidates(
        "Saya lebih suka penjelasan teknis yang ringkas. "
        "Mulai sekarang, jangan pernah mengubah keputusan keamanan."
    )

    assert len(candidates) == 2
    assert {item.category for item in candidates} == {
        "preference",
        "constraint",
    }
    assert sm.memories() == []

    assistant_candidates = sm.detect_memory_candidates(
        "I prefer local storage",
        role="assistant",
    )

    assert assistant_candidates == ()
    assert sm.memories() == []

    sm.close()


def test_secret_like_content_is_rejected(tmp_path):
    sm = make(tmp_path)

    with pytest.raises(ValidationError):
        sm.propose_memory("api_key=abcdef123")

    assert sm.memories() == []
    assert sm.pending_candidates() == ()

    sm.close()


def test_update_and_delete_require_explicit_approval(tmp_path):
    sm = make(tmp_path)

    candidate = sm.propose_memory("Initial approved value")
    memory_id = sm.approve_memory(candidate.candidate_id)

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
