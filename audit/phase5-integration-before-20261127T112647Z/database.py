import os
import sqlite3
import stat
from contextlib import contextmanager
from pathlib import Path

from ..config.manager import _open_config_directory
from ..errors import ConfigError, StorageError


class SQLiteDatabase:
    """Secure local SQLite database foundation."""

    def __init__(self, path=None):
        self.path = Path(path) if path is not None else (
            Path.home() / ".local" / "share" / "cyhoedduss" / "nexus.db"
        )
        if not self.path.is_absolute():
            raise StorageError("Database path must be absolute.")

    def _prepare(self):
        directory_fd = None
        file_fd = None

        try:
            directory_fd = _open_config_directory(
                self.path.parent,
                create=True,
            )

            directory_info = os.fstat(directory_fd)
            if (
                not stat.S_ISDIR(directory_info.st_mode)
                or directory_info.st_uid != os.geteuid()
            ):
                raise StorageError("Database directory ownership is invalid.")

            os.fchmod(directory_fd, 0o700)

            flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
            flags |= getattr(os, "O_CLOEXEC", 0)

            try:
                file_fd = os.open(
                    self.path.name,
                    flags,
                    dir_fd=directory_fd,
                )
            except FileNotFoundError:
                create_flags = os.O_RDWR | os.O_CREAT | os.O_EXCL
                create_flags |= getattr(os, "O_NOFOLLOW", 0)
                create_flags |= getattr(os, "O_CLOEXEC", 0)
                file_fd = os.open(
                    self.path.name,
                    create_flags,
                    0o600,
                    dir_fd=directory_fd,
                )

            metadata = os.fstat(file_fd)
            if (
                not stat.S_ISREG(metadata.st_mode)
                or metadata.st_nlink != 1
                or metadata.st_uid != os.geteuid()
                or stat.S_IMODE(metadata.st_mode) & 0o077
            ):
                raise StorageError("Database file security check failed.")

            os.fchmod(file_fd, 0o600)

        except (OSError, ConfigError):
            raise StorageError("Unable to prepare secure database storage.") from None
        finally:
            if file_fd is not None:
                os.close(file_fd)
            if directory_fd is not None:
                os.close(directory_fd)

    @contextmanager
    def connection(self):
        self._prepare()
        connection = None

        try:
            connection = sqlite3.connect(
                str(self.path),
                timeout=5,
                isolation_level=None,
            )
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA synchronous = FULL")
            connection.execute("PRAGMA trusted_schema = OFF")

            enabled = connection.execute(
                "PRAGMA foreign_keys"
            ).fetchone()[0]
            if enabled != 1:
                raise StorageError("SQLite foreign keys could not be enabled.")

            yield connection

        except sqlite3.Error:
            raise StorageError("Database operation failed.") from None
        finally:
            if connection is not None:
                connection.close()

    @contextmanager
    def transaction(self):
        with self.connection() as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")
                yield connection
                connection.execute("COMMIT")
            except Exception:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise

    def initialize(self):
        with self.transaction() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL
                )
            """)

            version = connection.execute(
                "PRAGMA user_version"
            ).fetchone()[0]

            if version > 2:
                # Never downgrade or mutate a database from a newer release.
                return

            if version < 1:
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS personas (
                        id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        instructions TEXT NOT NULL,
                        description TEXT NOT NULL,
                        identity TEXT NOT NULL,
                        personality TEXT NOT NULL,
                        communication_style TEXT NOT NULL,
                        behavior TEXT NOT NULL,
                        values_text TEXT NOT NULL,
                        expertise TEXT NOT NULL,
                        appearance TEXT NOT NULL,
                        persona_type TEXT NOT NULL
                            CHECK(persona_type IN ('system', 'custom')),
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                """)
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS app_state (
                        state_key TEXT PRIMARY KEY,
                        persona_id TEXT NOT NULL REFERENCES personas(id)
                    )
                """)
                connection.execute("""
                    INSERT OR IGNORE INTO schema_migrations
                    (version, applied_at) VALUES (1, datetime('now'))
                """)
                connection.execute("PRAGMA user_version = 1")
                version = 1

            if version < 2:
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS conversations (
                        id TEXT PRIMARY KEY,
                        provider TEXT NOT NULL,
                        title TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                """)
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS messages (
                        id TEXT PRIMARY KEY,
                        conversation_id TEXT NOT NULL
                            REFERENCES conversations(id) ON DELETE CASCADE,
                        role TEXT NOT NULL
                            CHECK(role IN ('user', 'assistant')),
                        content TEXT NOT NULL,
                        provider TEXT NOT NULL,
                        model TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                """)
                connection.execute("""
                    CREATE INDEX IF NOT EXISTS idx_messages_conversation
                    ON messages(conversation_id, created_at, id)
                """)
                connection.execute("""
                    CREATE INDEX IF NOT EXISTS idx_conversations_updated
                    ON conversations(updated_at DESC)
                """)
                connection.execute("""
                    INSERT OR IGNORE INTO schema_migrations
                    (version, applied_at) VALUES (2, datetime('now'))
                """)
                connection.execute("PRAGMA user_version = 2")
    def schema_version(self):
        with self.connection() as connection:
            return connection.execute(
                "PRAGMA user_version"
            ).fetchone()[0]
