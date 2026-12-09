import pytest

from cyhoedduss_smart_memory.engine import SmartMemory
from cyhoedduss_smart_memory.errors import ValidationError


@pytest.fixture
def memory(tmp_path):
    instance = SmartMemory(
        tmp_path / "smart-memory.db",
        passphrase="mnemos-test-passphrase-2026",
    )
    yield instance
    instance.close()


def test_history_session_has_stable_thread_mapping(memory):
    thread_id = memory.get_or_create_history_thread(
        "history-session-001",
        "Percakapan pengujian",
    )

    assert memory.get_history_thread("history-session-001") == thread_id

    same_thread = memory.get_or_create_history_thread(
        "history-session-001",
        "Judul yang berbeda",
    )
    assert same_thread == thread_id


def test_history_summary_does_not_copy_messages(memory):
    thread_id = memory.get_or_create_history_thread(
        "history-session-002",
        "Tes ringkasan",
    )
    messages = [
        {"role": "user", "content": "Saya sedang mengerjakan proyek MNEMOS."},
        {"role": "assistant", "content": "Kita akan menguji kontinuitas."},
        {"role": "user", "content": "Pesan terbaru yang tetap berada di HISTORY."},
    ]

    summary = memory.update_summary_from_history(
        thread_id,
        messages,
        keep_recent=1,
    )

    assert "proyek MNEMOS" in summary
    assert "menguji kontinuitas" in summary
    assert "Pesan terbaru" not in summary

    conversation = memory.conversation(thread_id)
    assert conversation["messages"] == []
    assert conversation["summary"] == summary


def test_history_summary_preserves_previous_summary_when_no_older_messages(
    memory,
):
    thread_id = memory.get_or_create_history_thread(
        "history-session-003",
        "Tes ringkasan kosong",
    )
    messages = [
        {"role": "user", "content": "Pesan terbaru saja."},
    ]

    assert memory.update_summary_from_history(
        thread_id,
        messages,
        keep_recent=8,
    ) == ""


def test_history_mapping_rejects_invalid_session_id(memory):
    with pytest.raises(ValidationError):
        memory.get_history_thread(" ")

    with pytest.raises(ValidationError):
        memory.get_history_thread("x" * 129)


def test_history_summary_rejects_invalid_message_role(memory):
    thread_id = memory.get_or_create_history_thread(
        "history-session-005",
        "Tes validasi",
    )

    with pytest.raises(ValidationError):
        memory.update_summary_from_history(
            thread_id,
            [{"role": "system", "content": "Pesan tidak valid."}],
            keep_recent=0,
        )
