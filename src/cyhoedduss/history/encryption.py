"""Vault-backed encryption primitives for local conversation history."""

import os

from cryptography.fernet import Fernet, InvalidToken

from ..errors import CredentialError, StorageError, ValidationError
from ..models import utc_now


class HistoryCipher:
    """Encrypt HISTORY content using a key derived from the unlocked Vault."""

    VERSION = 1
    PREFIX = "fernet:v1:"

    def __init__(self, database, vault):
        if database is None or vault is None:
            raise ValidationError("Database dan Vault diperlukan.")
        self._database = database
        self._vault = vault

    def prepare(self):
        """Create metadata and classify existing records without migrating them."""
        self._database.initialize()

        try:
            with self._database.transaction() as db:
                db.execute("""
                    CREATE TABLE IF NOT EXISTS history_encryption (
                        id INTEGER PRIMARY KEY CHECK(id = 1),
                        version INTEGER NOT NULL,
                        salt BLOB NOT NULL,
                        status TEXT NOT NULL CHECK(
                            status IN ('active', 'migration_required')
                        ),
                        created_at TEXT NOT NULL
                    )
                """)

                row = db.execute("""
                    SELECT version, salt, status
                    FROM history_encryption WHERE id = 1
                """).fetchone()

                if row is not None:
                    version, salt, status = row
                    if (
                        version != self.VERSION
                        or not isinstance(salt, bytes)
                        or len(salt) != 16
                        or status not in ("active", "migration_required")
                    ):
                        raise StorageError(
                            "Metadata enkripsi HISTORY tidak valid."
                        )
                    return status

                conversations = db.execute(
                    "SELECT COUNT(*) FROM conversations"
                ).fetchone()[0]
                messages = db.execute(
                    "SELECT COUNT(*) FROM messages"
                ).fetchone()[0]

                status = (
                    "migration_required"
                    if conversations or messages
                    else "active"
                )

                db.execute("""
                    INSERT INTO history_encryption
                    (id, version, salt, status, created_at)
                    VALUES (1, ?, ?, ?, ?)
                """, (
                    self.VERSION,
                    os.urandom(16),
                    status,
                    utc_now().isoformat(),
                ))

                return status

        except StorageError:
            raise
        except Exception as exc:
            raise StorageError(
                "Gagal menyiapkan metadata enkripsi HISTORY."
            ) from exc

    def _get_fernet(self):
        if not getattr(self._vault, "is_unlocked", False):
            raise CredentialError(
                "Buka Vault sebelum mengakses HISTORY."
            )

        try:
            with self._database.connection() as db:
                row = db.execute("""
                    SELECT version, salt, status
                    FROM history_encryption WHERE id = 1
                """).fetchone()
        except Exception as exc:
            raise StorageError(
                "Metadata enkripsi HISTORY tidak tersedia."
            ) from exc

        if row is None:
            raise StorageError(
                "Metadata enkripsi HISTORY belum disiapkan."
            )

        version, salt, status = row
        if (
            version != self.VERSION
            or not isinstance(salt, bytes)
            or len(salt) != 16
            or status not in ("active", "migration_required")
        ):
            raise StorageError(
                "Metadata enkripsi HISTORY tidak valid."
            )

        if status != "active":
            raise StorageError(
                "Migrasi HISTORY diperlukan sebelum riwayat dapat diakses."
            )

        try:
            return self._vault.derive_history_fernet(salt)
        except CredentialError:
            raise
        except Exception as exc:
            raise StorageError(
                "Kunci enkripsi HISTORY tidak dapat diturunkan."
            ) from exc

    def encrypt(self, plaintext):
        if not isinstance(plaintext, str):
            raise ValidationError("Konten HISTORY harus berupa teks.")

        fernet = self._get_fernet()
        try:
            token = fernet.encrypt(plaintext.encode("utf-8"))
            return self.PREFIX + token.decode("ascii")
        except Exception as exc:
            raise StorageError(
                "Gagal mengenkripsi konten HISTORY."
            ) from exc

    def decrypt(self, ciphertext):
        if not isinstance(ciphertext, str):
            raise ValidationError("Konten terenkripsi tidak valid.")

        if not ciphertext.startswith(self.PREFIX):
            raise StorageError(
                "Format konten HISTORY bukan ciphertext yang dikenal."
            )

        fernet = self._get_fernet()
        token = ciphertext[len(self.PREFIX):]

        try:
            return fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except (InvalidToken, UnicodeError, ValueError):
            raise StorageError(
                "Konten HISTORY tidak dapat didekripsi."
            ) from None
