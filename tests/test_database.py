import os
import sqlite3
import stat

import pytest

from cyhoedduss.storage.database import SQLiteDatabase, StorageError


def test_database_initializes_schema_metadata(tmp_path):
    database = SQLiteDatabase(tmp_path / "data" / "nexus.db")

    database.initialize()

    assert database.path.exists()
    assert database.schema_version() == 2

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
