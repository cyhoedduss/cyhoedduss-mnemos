import pytest

from cyhoedduss.errors import CredentialError, StorageError
from cyhoedduss.history.encryption import HistoryCipher
from cyhoedduss.storage.database import SQLiteDatabase
from cyhoedduss.vault_session import VaultSessionManager


PASSPHRASE = "correct horse battery staple"


@pytest.fixture
def encrypted_history(tmp_path):
    database = SQLiteDatabase(tmp_path / "private" / "history.db")
    vault = VaultSessionManager(tmp_path / "vault.json")
    vault.initialize(PASSPHRASE, PASSPHRASE)
    cipher = HistoryCipher(database, vault)
    try:
        yield database, vault, cipher
    finally:
        vault.close()


def test_empty_database_is_prepared_as_encrypted(encrypted_history):
    _, _, cipher = encrypted_history

    assert cipher.prepare() == "active"
    assert cipher.prepare() == "active"


def test_encrypt_decrypt_round_trip(encrypted_history):
    _, _, cipher = encrypted_history
    cipher.prepare()

    plaintext = "Pesan rahasia CYHOEDDUSS"
    encrypted = cipher.encrypt(plaintext)

    assert encrypted.startswith(HistoryCipher.PREFIX)
    assert plaintext not in encrypted
    assert cipher.decrypt(encrypted) == plaintext


def test_locked_vault_rejects_encryption_and_decryption(encrypted_history):
    _, vault, cipher = encrypted_history
    cipher.prepare()
    vault.lock()

    with pytest.raises(CredentialError):
        cipher.encrypt("rahasia")

    with pytest.raises(CredentialError):
        cipher.decrypt(HistoryCipher.PREFIX + "invalid")


def test_existing_plaintext_records_require_migration(tmp_path):
    database = SQLiteDatabase(tmp_path / "private" / "history.db")
    database.initialize()

    with database.transaction() as db:
        db.execute("""
            INSERT INTO conversations
            (id, provider, title, created_at, updated_at)
            VALUES ('session-1', 'gemini', 'Judul lama', 'now', 'now')
        """)

    vault = VaultSessionManager(tmp_path / "vault.json")
    vault.initialize(PASSPHRASE, PASSPHRASE)
    cipher = HistoryCipher(database, vault)

    try:
        assert cipher.prepare() == "migration_required"

        with pytest.raises(StorageError, match="Migrasi HISTORY"):
            cipher.encrypt("pesan baru")

        with database.connection() as db:
            row = db.execute(
                "SELECT title FROM conversations WHERE id = 'session-1'"
            ).fetchone()
        assert row[0] == "Judul lama"
    finally:
        vault.close()


def test_ciphertext_with_wrong_key_is_rejected(encrypted_history):
    database, _, cipher = encrypted_history
    cipher.prepare()
    ciphertext = cipher.encrypt("pesan rahasia")

    # Changing the metadata salt derives a different HISTORY key.
    with database.transaction() as db:
        db.execute(
            "UPDATE history_encryption SET salt = ? WHERE id = 1",
            (b"Z" * 16,),
        )

    with pytest.raises(StorageError, match="tidak dapat didekripsi"):
        cipher.decrypt(ciphertext)


def test_plaintext_is_never_accepted_as_ciphertext(encrypted_history):
    _, _, cipher = encrypted_history
    cipher.prepare()

    with pytest.raises(StorageError, match="bukan ciphertext"):
        cipher.decrypt("pesan plaintext")
