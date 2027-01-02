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


def test_close_releases_connection_and_key(memory):
    assert memory.store._conn is not None
    assert memory.store._fernet is not None

    memory.close()

    assert memory.store._conn is None
    assert memory.store._fernet is None


def test_close_is_idempotent(memory):
    memory.close()
    memory.close()

    assert memory.store._conn is None
    assert memory.store._fernet is None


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
        with pytest.raises(
            RuntimeError,
            match="simulated SQLite close failure",
        ):
            instance.close()

        assert instance.store._fernet is None
        assert instance.store._conn is None
    finally:
        instance.store._conn = None
        instance.store._fernet = None
        original_connection.close()
