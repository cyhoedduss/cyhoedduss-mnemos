import pytest

from cyhoedduss.errors import ValidationError
from cyhoedduss.history import HistoryManager, SessionManager
from cyhoedduss.storage.database import SQLiteDatabase


@pytest.fixture
def managers(tmp_path):
    from cyhoedduss.vault_session import VaultSessionManager

    database = SQLiteDatabase(tmp_path / "private" / "nexus.db")
    vault = VaultSessionManager(tmp_path / "vault.json")
    vault.initialize("test-history-passphrase", "test-history-passphrase")
    return SessionManager(database, vault), HistoryManager(database, vault)


def test_session_create_and_list(managers):
    sessions, _ = managers
    created = sessions.create("gemini", "Percakapan pertama")

    assert created["provider"] == "gemini"
    assert created["title"] == "Percakapan pertama"
    assert sessions.get(created["id"])["id"] == created["id"]
    assert sessions.list_sessions()[0]["id"] == created["id"]


def test_exchange_persists_both_messages(managers):
    sessions, history = managers
    session = sessions.create("groq", "Uji riwayat")

    messages = history.add_exchange(
        session["id"], "Halo", "Halo juga.", "groq", "openai/gpt-oss-20b"
    )

    assert [item["role"] for item in messages] == ["user", "assistant"]
    assert history.get_context(session["id"]) == [
        {"role": "user", "content": "Halo"},
        {"role": "assistant", "content": "Halo juga."},
    ]
    assert history.latest_model(session["id"]) == "openai/gpt-oss-20b"


def test_exchange_rejects_provider_mismatch(managers):
    sessions, history = managers
    session = sessions.create("gemini", "Uji provider")

    with pytest.raises(ValidationError):
        history.add_exchange(
            session["id"], "Halo", "Jawaban", "groq", "model-x"
        )

    assert history.get_messages(session["id"]) == []


def test_delete_session_cascades_messages(managers):
    sessions, history = managers
    session = sessions.create("gemini", "Hapus saya")
    history.add_exchange(session["id"], "Tanya", "Jawab", "gemini", "model-x")

    assert sessions.delete(session["id"]) is True
    assert sessions.get(session["id"]) is None
    assert history.get_messages(session["id"]) == []
    assert sessions.delete(session["id"]) is False


def test_session_and_message_validation(managers):
    sessions, history = managers

    with pytest.raises(ValidationError):
        sessions.create("", "Judul")

    session = sessions.create("gemini", "Valid")
    with pytest.raises(ValidationError):
        history.add_exchange(
            session["id"], "", "Jawaban", "gemini", "model-x"
        )

def test_history_is_encrypted_at_rest(managers):
    sessions, history = managers
    session = sessions.create("gemini", "Judul rahasia")
    history.add_exchange(
        session["id"], "Pesan rahasia", "Jawaban rahasia", "gemini", "model-x"
    )

    with history._database.connection() as db:
        stored_title = db.execute(
            "SELECT title FROM conversations WHERE id = ?",
            (session["id"],),
        ).fetchone()[0]
        stored_contents = db.execute(
            "SELECT content FROM messages WHERE conversation_id = ?",
            (session["id"],),
        ).fetchall()

    assert stored_title.startswith("fernet:v1:")
    assert "Judul rahasia" not in stored_title
    assert all(row[0].startswith("fernet:v1:") for row in stored_contents)
    assert all(
        secret not in row[0]
        for row in stored_contents
        for secret in ("Pesan rahasia", "Jawaban rahasia")
    )
