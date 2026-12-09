import pytest

from cyhoedduss_smart_memory.engine import SmartMemory
from cyhoedduss_smart_memory.errors import LockedError


PASSPHRASE = "mnemos-lifecycle-test-passphrase-2026"


@pytest.fixture
def memory(tmp_path):
    instance = SmartMemory(
        tmp_path / "smart-memory.db",
        passphrase=PASSPHRASE,
    )
    yield instance
    instance.close()


def test_close_releases_connection_key_and_pending_candidates(memory):
    memory.propose_memory(
        "Preferensi pengujian lifecycle Smart Memory."
    )

    assert memory.store._conn is not None
    assert memory.store._fernet is not None
    assert memory.pending_candidates()

    memory.close()

    assert memory.store._conn is None
    assert memory.store._fernet is None
    assert memory._pending == {}


def test_close_is_idempotent(memory):
    memory.close()
    memory.close()

    assert memory.store._conn is None
    assert memory.store._fernet is None
    assert memory._pending == {}


def test_store_rejects_operations_after_close(memory):
    memory.close()

    with pytest.raises(LockedError, match="Store is closed"):
        memory.store.get("record-after-close")


def test_close_clears_fernet_when_sqlite_close_fails(tmp_path):
    instance = SmartMemory(
        tmp_path / "smart-memory-close-failure.db",
        passphrase=PASSPHRASE,
    )
    original_connection = instance.store._conn

    class FailingConnection:
        def close(self):
            raise RuntimeError("simulated SQLite close failure")

    failing_connection = FailingConnection()
    instance.store._conn = failing_connection

    try:
        instance.propose_memory(
            "Kandidat untuk pengujian kegagalan penutupan."
        )

        with pytest.raises(
            RuntimeError,
            match="simulated SQLite close failure",
        ):
            instance.close()

        assert instance._pending == {}
        assert instance.store._fernet is None
        assert instance.store._conn is None
    finally:
        instance.store._conn = None
        instance.store._fernet = None
        original_connection.close()
