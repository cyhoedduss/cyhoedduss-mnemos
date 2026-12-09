import pytest

from cyhoedduss.app import NexusApplication
from cyhoedduss.config import ConfigManager
from cyhoedduss.core import CoreEngine
from cyhoedduss.storage.database import SQLiteDatabase
from cyhoedduss.vault_session import VaultSessionManager, VaultState


PASSPHRASE = "correct horse battery staple"


def make_app(tmp_path, *, input_fn=None, secret_fn=None):
    vault = VaultSessionManager(tmp_path / "vault.json")
    vault.initialize(PASSPHRASE, PASSPHRASE)
    database = SQLiteDatabase(tmp_path / "private" / "nexus.db")
    engine = CoreEngine(vault_session_manager=vault)

    app = NexusApplication(
        input_fn=input_fn or (lambda prompt: ""),
        secret_fn=secret_fn or (lambda prompt: PASSPHRASE),
        output=lambda value="": None,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        database=database,
        color=False,
    )
    return app, vault


def test_app_vault_lock_unlock_reopens_smart_memory_and_preserves_data(tmp_path):
    app, vault = make_app(tmp_path)
    try:
        assert app._open_smart_memory() is True
        original_memory = app.smart_memory
        thread_id = original_memory.start_conversation("Lifecycle test")
        original_memory.add_message(thread_id, "user", "data uji lifecycle")

        app._vault_command("lock")

        assert vault.state is VaultState.LOCKED
        assert app.smart_memory is None
        assert original_memory.store._conn is None
        assert original_memory.store._fernet is None

        app._vault_command("unlock")

        assert vault.state is VaultState.UNLOCKED
        assert app.smart_memory is not None
        assert app.smart_memory is not original_memory

        restored = app.smart_memory.conversation(thread_id)
        assert "data uji lifecycle" in repr(restored)
    finally:
        app._close_smart_memory()
        vault.close()


def test_app_vault_lock_locks_vault_even_if_smart_memory_close_fails(tmp_path):
    app, vault = make_app(tmp_path)

    class FailingClose:
        def close(self):
            raise RuntimeError("simulated close failure")

    app.smart_memory = FailingClose()
    try:
        with pytest.raises(RuntimeError, match="simulated close failure"):
            app._vault_command("lock")

        assert app.smart_memory is None
        assert vault.state is VaultState.LOCKED
    finally:
        vault.close()


def test_app_exit_closes_smart_memory_before_closing_vault(tmp_path):
    app, vault = make_app(tmp_path, input_fn=lambda prompt: "0")
    assert app._open_smart_memory() is True
    memory = app.smart_memory

    app.run()

    assert app.smart_memory is None
    assert memory.store._conn is None
    assert memory.store._fernet is None
    assert vault.state is VaultState.CLOSED
