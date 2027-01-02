import os
import sqlite3
import stat

import pytest

from cyhoedduss.storage.database import SQLiteDatabase, StorageError


def test_database_initializes_schema_metadata(tmp_path):
    database = SQLiteDatabase(tmp_path / "data" / "nexus.db")

    database.initialize()

    assert database.path.exists()
    with database.connection() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 2

    with database.connection() as connection:
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }

    assert {
        "schema_migrations", "personas", "app_state",
        "conversations", "messages",
    } <= tables

def test_database_uses_restricted_permissions(tmp_path):
    database = SQLiteDatabase(tmp_path / "private" / "nexus.db")
    database.initialize()

    assert stat.S_IMODE(database.path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(database.path.stat().st_mode) == 0o600


def test_database_enables_foreign_keys(tmp_path):
    database = SQLiteDatabase(tmp_path / "nexus.db")

    with database.connection() as connection:
        enabled = connection.execute("PRAGMA foreign_keys").fetchone()[0]

    assert enabled == 1


def test_transaction_rolls_back_on_failure(tmp_path):
    database = SQLiteDatabase(tmp_path / "nexus.db")
    database.initialize()

    with pytest.raises(RuntimeError):
        with database.transaction() as connection:
            connection.execute(
                "CREATE TABLE rollback_probe (value TEXT)"
            )
            raise RuntimeError("forced rollback")

    with database.connection() as connection:
        result = connection.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name = 'rollback_probe'"
        ).fetchone()

    assert result is None


def test_database_rejects_symlink_file(tmp_path):
    target = tmp_path / "target.db"
    target.touch()
    link = tmp_path / "linked.db"
    link.symlink_to(target)

    database = SQLiteDatabase(link)

    with pytest.raises(StorageError):
        database.initialize()


def test_database_rejects_relative_path():
    with pytest.raises(StorageError):
        SQLiteDatabase("relative/nexus.db")


def test_database_rejects_hard_linked_file(tmp_path):
    if not hasattr(os, "link"):
        pytest.skip("Hard-link creation is unavailable on this platform.")

    original = tmp_path / "original.db"
    original.touch()
    linked = tmp_path / "linked.db"
    os.link(original, linked)

    database = SQLiteDatabase(linked)

    with pytest.raises(StorageError):
        database.initialize()


def test_database_rejects_non_regular_file(tmp_path):
    directory = tmp_path / "not-a-database"
    directory.mkdir()

    database = SQLiteDatabase(directory)

    with pytest.raises(StorageError):
        database.initialize()



def test_initialize_does_not_mutate_newer_database(tmp_path):
    database = SQLiteDatabase(tmp_path / "nexus.db")

    with database.connection() as connection:
        connection.execute(
            "CREATE TABLE legacy_marker (value TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO legacy_marker (value) VALUES (?)",
            ("preserve-me",),
        )
        connection.execute("PRAGMA user_version = 7")
        schema_before = connection.execute(
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
        ).fetchall()

    database.initialize()

    with database.connection() as connection:
        schema_after = connection.execute(
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
        ).fetchall()
        marker_rows = connection.execute(
            "SELECT value FROM legacy_marker"
        ).fetchall()
        migration_table = connection.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name = 'schema_migrations'"
        ).fetchone()
        version = connection.execute("PRAGMA user_version").fetchone()[0]

    assert version == 7
    assert schema_after == schema_before
    assert marker_rows == [("preserve-me",)]
    assert migration_table is None

def test_database_rejects_path_replacement_during_connection(
    tmp_path, monkeypatch
):
    import cyhoedduss.storage.database as database_module

    database = SQLiteDatabase(tmp_path / "nexus.db")
    database.initialize()

    original_path = database.path
    held_path = tmp_path / "original-held.db"
    original_connect = sqlite3.connect
    replaced = False

    def replace_before_connect(database_name, *args, **kwargs):
        nonlocal replaced

        if not replaced:
            replaced = True
            os.replace(original_path, held_path)

            replacement = original_connect(original_path)
            replacement.execute(
                "CREATE TABLE replacement_marker (value TEXT NOT NULL)"
            )
            replacement.execute(
                "INSERT INTO replacement_marker VALUES ('replacement')"
            )
            replacement.commit()
            replacement.close()

        return original_connect(database_name, *args, **kwargs)

    monkeypatch.setattr(
        database_module.sqlite3,
        "connect",
        replace_before_connect,
    )

    with pytest.raises(StorageError, match="identity changed"):
        with database.connection():
            pytest.fail("Replaced database path must not be accepted.")

    original = original_connect(held_path)
    original_version = original.execute(
        "PRAGMA user_version"
    ).fetchone()[0]
    original.close()

    replacement = original_connect(original_path)
    replacement_rows = replacement.execute(
        "SELECT value FROM replacement_marker"
    ).fetchall()
    replacement.close()

    assert original_version == 2
    assert replacement_rows == [("replacement",)]


def test_database_rejects_replacement_while_connection_is_active(
    tmp_path,
):
    database = SQLiteDatabase(tmp_path / "nexus.db")
    database.initialize()

    original_path = database.path
    held_path = tmp_path / "original-held.db"

    with pytest.raises(StorageError, match="identity changed"):
        with database.connection() as connection:
            os.replace(original_path, held_path)
            replacement = sqlite3.connect(original_path)
            replacement.close()
            connection.execute("SELECT 1")

    assert held_path.exists()
    assert original_path.exists()


def test_transaction_rejects_replacement_before_commit(
    tmp_path,
):
    database = SQLiteDatabase(tmp_path / "nexus.db")
    database.initialize()

    with database.transaction() as connection:
        connection.execute("""
            CREATE TABLE transaction_probe (
                value TEXT NOT NULL
            )
        """)

    original_path = database.path
    held_path = tmp_path / "transaction-original.db"

    with pytest.raises(StorageError, match="identity changed"):
        with database.transaction() as connection:
            connection.execute(
                "INSERT INTO transaction_probe (value) VALUES (?)",
                ("must-not-commit",),
            )

            os.replace(original_path, held_path)
            replacement = sqlite3.connect(original_path)
            replacement.execute("""
                CREATE TABLE replacement_marker (
                    value TEXT NOT NULL
                )
            """)
            replacement.commit()
            replacement.close()

    # The replacement database must remain untouched by the old connection.
    replacement = sqlite3.connect(original_path)
    marker = replacement.execute(
        "SELECT name FROM sqlite_master "
        "WHERE type = 'table' AND name = 'replacement_marker'"
    ).fetchone()
    replacement.close()

    assert marker == ("replacement_marker",)

    # The original database transaction must have been rolled back.
    original = sqlite3.connect(held_path)
    original_rows = original.execute(
        "SELECT value FROM transaction_probe"
    ).fetchall()
    original.close()

    assert original_rows == []
