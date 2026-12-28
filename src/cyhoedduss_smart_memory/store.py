"""Encrypted SQLite persistence. Payloads are Fernet-encrypted; indexes are minimal metadata."""
import json, os, sqlite3, threading, base64, stat, re
from pathlib import Path
from typing import Any
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from .errors import IntegrityError, LockedError, ValidationError

_SECRET_ASSIGNMENT = re.compile(
    r"(?i)(api[_ -]?key|access[_ -]?token|auth[_ -]?token|"
    r"refresh[_ -]?token|client[_ -]?secret|private[_ -]?key|"
    r"password|passwd|pwd|sandi|cookie|secret|(?<![a-z])pin)\s*[:=]\s*['\"]?\S+"
)
_SECRET_TOKEN = re.compile(
    r"(?i)\b(?:bearer\s+[A-Za-z0-9._~+/-]{12,}|"
    r"sk-[-A-Za-z0-9_]{12,}|(?:gsk|hf|ghp|gho|ghu|ghs|github_pat|npm)_[A-Za-z0-9_-]{12,}|"
    r"(?:glpat|xox[baprs])-[-A-Za-z0-9_]{12,}|"
    r"AIza[0-9A-Za-z_-]{30,}|(?:AKIA|ASIA)[0-9A-Z]{16}|"
    r"\d{6,12}:[A-Za-z0-9_-]{30,}|"
    r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.)"
)
_SECRET_PRIVATE_KEY = re.compile(
    r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"
)
_SECRET_KEY_RE = re.compile(
    r"(?i)(api[_ -]?key|access[_ -]?token|auth[_ -]?token|"
    r"refresh[_ -]?token|client[_ -]?secret|private[_ -]?key|"
    r"password|passwd|cookie|secret)"
)

def _contains_secret_like(value):
    pending = [value]
    seen = set()
    visited = 0
    while pending:
        item = pending.pop()
        visited += 1
        if visited > 100_000:
            raise ValidationError("Payload structure exceeds the validation limit")
        if isinstance(item, str):
            if (
                _SECRET_ASSIGNMENT.search(item)
                or _SECRET_TOKEN.search(item)
                or _SECRET_PRIVATE_KEY.search(item)
            ):
                return True
        elif isinstance(item, dict):
            identity = id(item)
            if identity in seen:
                continue
            seen.add(identity)
            for key, child in item.items():
                if isinstance(key, str) and _SECRET_KEY_RE.search(key) and child not in (None, "", [], {}):
                    return True
                pending.append(child)
        elif isinstance(item, (list, tuple)):
            identity = id(item)
            if identity in seen:
                continue
            seen.add(identity)
            pending.extend(item)
    return False

class EncryptedStore:
    def __init__(
        self,
        path: str | Path,
        passphrase: str | None = None,
        *,
        key_factory=None,
    ):
        if (passphrase is None) == (key_factory is None):
            raise ValidationError(
                "Provide exactly one encryption key source"
            )
        if passphrase is not None and (
            not isinstance(passphrase, str)
            or not 10 <= len(passphrase) <= 1024
        ):
            raise ValidationError(
                "Passphrase must contain 10..1024 characters"
            )
        if key_factory is not None and not callable(key_factory):
            raise ValidationError("Invalid encryption key factory")

        # Factory hanya digunakan selama inisialisasi.
        # Tidak disimpan pada instance.
        def derive_store_key(salt):
            if key_factory is not None:
                key = key_factory(salt)
                if not isinstance(key, Fernet):
                    raise ValidationError(
                        "Key factory must return a Fernet instance"
                    )
                return key

            kdf = Scrypt(
                salt=salt,
                length=32,
                n=2**14,
                r=8,
                p=1,
            )
            return Fernet(
                base64.urlsafe_b64encode(
                    kdf.derive(passphrase.encode("utf-8"))
                )
            )
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            parent_info = self.path.parent.lstat()
            if not stat.S_ISDIR(parent_info.st_mode):
                raise ValidationError("Database parent must be a real directory")
            if stat.S_IMODE(parent_info.st_mode) & 0o077:
                raise ValidationError("Database directory permissions must be 0700")
            path_info = self.path.lstat()
        except FileNotFoundError:
            path_info = None
        except OSError as exc:
            raise ValidationError("Database path cannot be inspected") from exc

        if path_info is not None:
            if not stat.S_ISREG(path_info.st_mode):
                raise ValidationError("Database path must be a regular file")
            if path_info.st_nlink != 1:
                raise ValidationError("Database file must not have multiple hard links")

        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        try:
            opened_path_info = self.path.lstat()
            if (
                not stat.S_ISREG(opened_path_info.st_mode)
                or opened_path_info.st_nlink != 1
                or path_info is not None and (
                    opened_path_info.st_dev != path_info.st_dev
                    or opened_path_info.st_ino != path_info.st_ino
                )
            ):
                raise ValidationError("Database path changed during initialization")
        except Exception:
            self._conn.close()
            self._conn = None
            raise
        self._fernet = None
        try:
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA secure_delete=ON")
            self._conn.execute("PRAGMA trusted_schema=OFF")
            self._conn.executescript("""
              CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value BLOB NOT NULL);
              CREATE TABLE IF NOT EXISTS records (
                record_id TEXT PRIMARY KEY, kind TEXT NOT NULL, project_id TEXT, thread_id TEXT,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL, version INTEGER NOT NULL,
                ciphertext BLOB NOT NULL
              );
              CREATE INDEX IF NOT EXISTS idx_records_kind ON records(kind);
              CREATE INDEX IF NOT EXISTS idx_records_project ON records(project_id);
              CREATE INDEX IF NOT EXISTS idx_records_thread ON records(thread_id);
            """)
            salt_row = self._conn.execute(
                "SELECT value FROM settings WHERE key='salt'"
            ).fetchone()
            verifier_row = self._conn.execute(
                "SELECT value FROM settings WHERE key='verifier'"
            ).fetchone()
            record_count = self._conn.execute(
                "SELECT COUNT(*) FROM records"
            ).fetchone()[0]
            settings_count = self._conn.execute(
                "SELECT COUNT(*) FROM settings"
            ).fetchone()[0]

            # Initialize key metadata only for a genuinely empty store.
            if salt_row is None and verifier_row is None:
                if record_count != 0 or settings_count != 0:
                    self._conn.close()
                    raise LockedError("Security metadata is missing or inconsistent")

                salt = os.urandom(16)
                self._fernet = derive_store_key(salt)
                token = self._fernet.encrypt(b"CYHOEDDUSS-SMART-MEMORY-KEY-CHECK")

                try:
                    with self._conn:
                        self._conn.execute(
                            "INSERT INTO settings(key,value) VALUES('salt',?)",
                            (salt,),
                        )
                        self._conn.execute(
                            "INSERT INTO settings(key,value) VALUES('verifier',?)",
                            (token,),
                        )
                except Exception:
                    self._conn.close()
                    raise

            elif salt_row is None or verifier_row is None:
                self._conn.close()
                raise LockedError("Security metadata is missing or inconsistent")

            else:
                salt = bytes(salt_row[0])
                if len(salt) != 16:
                    self._conn.close()
                    raise LockedError(
                        "Smart Memory encryption metadata is invalid"
                    )
                self._fernet = derive_store_key(salt)

                try:
                    if self._fernet.decrypt(bytes(verifier_row[0])) != (
                        b"CYHOEDDUSS-SMART-MEMORY-KEY-CHECK"
                    ):
                        raise InvalidToken
                except InvalidToken as exc:
                    self._conn.close()
                    self._fernet = None
                    raise LockedError(
                        "Incorrect passphrase or damaged database"
                    ) from exc
            try:
                self._secure_sqlite_files()
            except Exception:
                self._conn.close()
                self._conn = None
                self._fernet = None
                raise

        except Exception:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None
            self._fernet = None
            raise

    def _secure_sqlite_files(self):
        nofollow = getattr(os, "O_NOFOLLOW", None)
        if nofollow is None:
            raise ValidationError("Secure no-follow file opening is unavailable")

        for path in (
            self.path,
            Path(str(self.path) + "-wal"),
            Path(str(self.path) + "-shm"),
        ):
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise ValidationError("SQLite file cannot be inspected") from exc

            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValidationError("SQLite files must be regular files without extra links")

            fd = None
            try:
                fd = os.open(path, os.O_RDONLY | nofollow)
                opened = os.fstat(fd)
                if (
                    not stat.S_ISREG(opened.st_mode)
                    or opened.st_nlink != 1
                    or opened.st_dev != info.st_dev
                    or opened.st_ino != info.st_ino
                ):
                    raise ValidationError("SQLite file changed during security check")
                os.fchmod(fd, 0o600)
                verified = os.fstat(fd)
                if (
                    not stat.S_ISREG(verified.st_mode)
                    or verified.st_nlink != 1
                    or stat.S_IMODE(verified.st_mode) != 0o600
                ):
                    raise ValidationError("SQLite file permissions are not secure")
            except OSError as exc:
                raise ValidationError("SQLite file permissions could not be secured") from exc
            finally:
                if fd is not None:
                    os.close(fd)

    def _check(self):
        if self._conn is None: raise LockedError("Store is closed")

    MAX_RECORD_BYTES = 1_048_576
    MAX_RECORDS = 100_000
    MAX_STORE_BYTES = 64 * 1024 * 1024
    MAX_EXPORT_BYTES = 64 * 1024 * 1024

    def put(self, record_id: str, kind: str, payload: dict[str, Any], project_id=None, thread_id=None,
            created_at=None, updated_at=None, version=1):
        self.put_batch([{
            "record_id": record_id, "kind": kind, "payload": payload,
            "project_id": project_id, "thread_id": thread_id,
            "created_at": created_at, "updated_at": updated_at, "version": version,
        }])

    def put_batch(self, records):
        """Atomically insert/update a bounded batch using optimistic versions."""
        if not isinstance(records, (list, tuple)) or not records or len(records) > 100:
            raise ValidationError("A batch must contain 1..100 records")

        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()
        prepared = []
        seen = set()

        def valid_text(value, field, limit, optional=False):
            if optional and value is None:
                return
            if not isinstance(value, str) or not value.strip() or len(value) > limit:
                raise ValidationError(f"Invalid {field}")

        for item in records:
            if not isinstance(item, dict):
                raise ValidationError("Invalid record batch item")
            record_id = item.get("record_id")
            kind = item.get("kind")
            payload = item.get("payload")
            project_id = item.get("project_id")
            thread_id = item.get("thread_id")
            created_at = item.get("created_at")
            updated_at = item.get("updated_at")
            if created_at is None:
                created_at = now
            if updated_at is None:
                updated_at = now
            version = item.get("version", 1)

            valid_text(record_id, "record_id", 256)
            valid_text(kind, "kind", 256)
            valid_text(project_id, "project_id", 256, optional=True)
            valid_text(thread_id, "thread_id", 256, optional=True)
            valid_text(created_at, "created_at", 128)
            valid_text(updated_at, "updated_at", 128)
            if record_id in seen:
                raise ValidationError("Duplicate record ID in batch")
            seen.add(record_id)
            if not isinstance(payload, dict):
                raise ValidationError("Payload must be a dictionary")
            if _contains_secret_like(payload):
                raise ValidationError("Payload appears to contain credential material")
            if isinstance(version, bool) or not isinstance(version, int) or version < 1:
                raise ValidationError("Version must be a positive integer")

            envelope = {
                "_meta": {
                    "record_id": record_id, "kind": kind,
                    "project_id": project_id, "thread_id": thread_id,
                    "created_at": created_at, "updated_at": updated_at,
                    "version": version,
                },
                "_payload": payload,
            }
            try:
                serialized = json.dumps(
                    envelope, ensure_ascii=False, separators=(",", ":"),
                    allow_nan=False,
                ).encode("utf-8")
            except (TypeError, ValueError, UnicodeError, OverflowError) as exc:
                raise ValidationError("Payload cannot be serialized as valid JSON") from exc
            if len(serialized) > self.MAX_RECORD_BYTES:
                raise ValidationError("Record exceeds the maximum encrypted payload size")
            prepared.append((
                record_id, kind, project_id, thread_id, created_at,
                updated_at, version, serialized,
            ))

        with self._lock:
            self._check()
            encrypted = [(*row[:7], self._fernet.encrypt(row[7])) for row in prepared]
            with self._conn:
                self._conn.execute("BEGIN IMMEDIATE")
                current_count, current_bytes = self._conn.execute(
                    "SELECT COUNT(*), COALESCE(SUM(length(ciphertext)),0) FROM records"
                ).fetchone()
                new_ids = 0
                projected_bytes = current_bytes
                for row in encrypted:
                    existing = self._conn.execute(
                        "SELECT version, length(ciphertext) FROM records WHERE record_id=?",
                        (row[0],),
                    ).fetchone()
                    if existing is None:
                        new_ids += 1
                    else:
                        projected_bytes -= existing[1]
                    projected_bytes += len(row[7])
                if current_count + new_ids > self.MAX_RECORDS:
                    raise ValidationError("Store record limit reached")
                if projected_bytes > self.MAX_STORE_BYTES:
                    raise ValidationError("Store encrypted data size limit reached")

                for row in encrypted:
                    existing = self._conn.execute(
                        "SELECT version FROM records WHERE record_id=?", (row[0],)
                    ).fetchone()
                    if existing is not None and row[6] != existing[0] + 1:
                        raise ValidationError("Stale record version; update was not applied")
                    if existing is None and row[6] != 1:
                        raise ValidationError("New records must start at version 1")
                    self._conn.execute(
                        """INSERT INTO records VALUES(?,?,?,?,?,?,?,?)
                        ON CONFLICT(record_id) DO UPDATE SET
                        kind=excluded.kind,
                        project_id=excluded.project_id,
                        thread_id=excluded.thread_id,
                        updated_at=excluded.updated_at,
                        version=excluded.version,
                        ciphertext=excluded.ciphertext""",
                        row,
                    )

    @staticmethod
    def _validate_filter_text(value, field, optional=False):
        if optional and value is None:
            return
        if (
            not isinstance(value, str)
            or not value.strip()
            or len(value) > 256
        ):
            raise ValidationError(f"Invalid {field}")

    def _decode_record_row(self, record_id: str, row):
        raw_ct = bytes(row[6])
        if len(raw_ct) > self.MAX_RECORD_BYTES * 2:
            raise IntegrityError("Encrypted record exceeds the accepted size limit")
        try:
            envelope = json.loads(self._fernet.decrypt(raw_ct).decode("utf-8"))
        except (InvalidToken, ValueError) as exc:
            raise IntegrityError("Encrypted record failed authentication") from exc
        expected = {
            "record_id": record_id,
            "kind": row[0],
            "project_id": row[1],
            "thread_id": row[2],
            "created_at": row[3],
            "updated_at": row[4],
            "version": row[5],
        }
        if (
            not isinstance(envelope, dict)
            or envelope.get("_meta") != expected
            or not isinstance(envelope.get("_payload"), dict)
        ):
            raise IntegrityError("Record metadata authentication failed")
        return {**expected, "payload": envelope["_payload"]}

    def get(self, record_id: str):
        self._validate_filter_text(record_id, "record_id")
        with self._lock:
            self._check()
            row = self._conn.execute(
                """SELECT kind,project_id,thread_id,created_at,updated_at,
                version,ciphertext FROM records WHERE record_id=?""",
                (record_id,),
            ).fetchone()
            return self._decode_record_row(record_id, row) if row else None

    def list(self, kind: str, project_id=None, thread_id=None, *, global_only=False):
        self._validate_filter_text(kind, "kind")
        if not isinstance(global_only, bool):
            raise ValidationError("global_only must be a boolean")
        if global_only and project_id is not None:
            raise ValidationError("global_only cannot be combined with project_id")
        self._validate_filter_text(project_id, "project_id", optional=True)
        self._validate_filter_text(thread_id, "thread_id", optional=True)
        with self._lock:
            self._check()
            sql = (
                "SELECT record_id,kind,project_id,thread_id,created_at,"
                "updated_at,version,ciphertext FROM records WHERE kind=?"
            )
            args = [kind]
            if project_id is not None:
                sql += " AND project_id=?"
                args.append(project_id)
            elif global_only:
                sql += " AND project_id IS NULL"
            if thread_id is not None:
                sql += " AND thread_id=?"
                args.append(thread_id)
            sql += " ORDER BY created_at"
            rows = self._conn.execute(sql, args).fetchall()
            return [self._decode_record_row(row[0], row[1:]) for row in rows]

    def delete(self, record_id: str, *, expected_version=None):
        self._validate_filter_text(record_id, "record_id")
        if expected_version is not None and (
            isinstance(expected_version, bool)
            or not isinstance(expected_version, int)
            or expected_version < 1
        ):
            raise ValidationError("Invalid expected record version")

        with self._lock:
            self._check()
            with self._conn:
                self._conn.execute("BEGIN IMMEDIATE")
                if expected_version is not None:
                    row = self._conn.execute(
                        "SELECT version FROM records WHERE record_id=?",
                        (record_id,),
                    ).fetchone()
                    if row is None:
                        return False
                    if row[0] != expected_version:
                        raise ValidationError("Stale record version; delete was not applied")
                cur = self._conn.execute(
                    "DELETE FROM records WHERE record_id=?",
                    (record_id,),
                )
                return cur.rowcount > 0

    def export_encrypted(self, destination: str | Path):
        """Atomically export a consistent encrypted snapshot."""
        with self._lock:
            self._check()
            stored_bytes, stored_count = self._conn.execute(
                "SELECT COALESCE(SUM(length(ciphertext)),0), COUNT(*) FROM records"
            ).fetchone()
            if stored_count > self.MAX_RECORDS or stored_bytes > self.MAX_EXPORT_BYTES:
                raise ValidationError("Encrypted store exceeds the export size limit")
            snapshot_rows = self._conn.execute(
                """SELECT record_id,kind,project_id,thread_id,created_at,
                updated_at,version,ciphertext FROM records"""
            ).fetchall()
            for row in snapshot_rows:
                if len(bytes(row[7])) > self.MAX_RECORD_BYTES * 2:
                    raise IntegrityError("Encrypted record exceeds the accepted size limit")
                try:
                    envelope = json.loads(self._fernet.decrypt(bytes(row[7])).decode("utf-8"))
                except (
                    InvalidToken, ValueError, UnicodeError, RecursionError
                ) as exc:
                    raise IntegrityError("Encrypted record failed authentication during export") from exc
                expected = {
                    "record_id": row[0], "kind": row[1], "project_id": row[2],
                    "thread_id": row[3], "created_at": row[4], "updated_at": row[5],
                    "version": row[6],
                }
                if (
                    not isinstance(envelope, dict)
                    or envelope.get("_meta") != expected
                    or not isinstance(envelope.get("_payload"), dict)
                ):
                    raise IntegrityError("Encrypted record metadata failed validation during export")
                if _contains_secret_like(envelope["_payload"]):
                    raise ValidationError("Stored payload appears to contain credential material")
            data = {
                "format": "cyhoedduss-smart-memory-export-v1",
                "salt": bytes(
                    self._conn.execute(
                        "SELECT value FROM settings WHERE key='salt'"
                    ).fetchone()[0]
                ).hex(),
                "verifier": bytes(
                    self._conn.execute(
                        "SELECT value FROM settings WHERE key='verifier'"
                    ).fetchone()[0]
                ).decode(),
                "records": [
                    [
                        r[0], r[1], r[2], r[3], r[4], r[5], r[6],
                        bytes(r[7]).decode()
                    ]
                    for r in snapshot_rows
                ],
            }

        payload = json.dumps(
            data, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        if len(payload) > self.MAX_EXPORT_BYTES:
            raise ValidationError("Encrypted export exceeds the maximum file size")

        p = Path(destination).expanduser()

        try:
            destination_resolved = p.resolve(strict=False)
            protected_paths = (
                self.path,
                Path(str(self.path) + "-wal"),
                Path(str(self.path) + "-shm"),
            )
            for protected in protected_paths:
                if destination_resolved == protected.resolve(strict=False):
                    raise ValidationError(
                        "Export destination must not overwrite an active SQLite file"
                    )
        except ValidationError:
            raise
        except OSError as exc:
            raise ValidationError("Export destination cannot be resolved") from exc

        try:
            p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            directory_fd = os.open(
                p.parent,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
            )
        except OSError as exc:
            raise ValidationError(
                "Export directory cannot be opened securely"
            ) from exc

        temp_name = None
        file_fd = None

        try:
            directory_info = os.fstat(directory_fd)
            if not stat.S_ISDIR(directory_info.st_mode):
                raise ValidationError(
                    "Export destination parent must be a real directory"
                )

            if stat.S_IMODE(directory_info.st_mode) & 0o077:
                raise ValidationError(
                    "Export directory permissions must be 0700"
                )

            try:
                existing = os.stat(
                    p.name,
                    dir_fd=directory_fd,
                    follow_symlinks=False,
                )
            except FileNotFoundError:
                existing = None

            if existing is not None:
                if (
                    not stat.S_ISREG(existing.st_mode)
                    or existing.st_nlink != 1
                ):
                    raise ValidationError(
                        "Export destination must be a regular file without extra links"
                    )

            for _ in range(10):
                candidate = f".{p.name}.{os.urandom(12).hex()}.tmp"
                try:
                    file_fd = os.open(
                        candidate,
                        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                        0o600,
                        dir_fd=directory_fd,
                    )
                    temp_name = candidate
                    break
                except FileExistsError:
                    continue
            else:
                raise ValidationError(
                    "Could not create a unique temporary export file"
                )

            with os.fdopen(file_fd, "wb") as stream:
                file_fd = None
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())

            info = os.stat(
                temp_name,
                dir_fd=directory_fd,
                follow_symlinks=False,
            )
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
                or stat.S_IMODE(info.st_mode) != 0o600
            ):
                raise ValidationError(
                    "Temporary export file is not secure"
                )

            os.rename(
                temp_name,
                p.name,
                src_dir_fd=directory_fd,
                dst_dir_fd=directory_fd,
            )
            temp_name = None
            os.fsync(directory_fd)

        except ValidationError:
            raise
        except OSError as exc:
            raise ValidationError("Atomic export failed") from exc
        finally:
            if file_fd is not None:
                try:
                    os.close(file_fd)
                except OSError:
                    pass

            if temp_name is not None:
                try:
                    os.unlink(temp_name, dir_fd=directory_fd)
                except OSError:
                    pass

            os.close(directory_fd)

    def import_encrypted(
        self, source: str | Path, source_passphrase: str, *, record_validator=None
    ):
        """Import a bounded, validated encrypted export."""
        if record_validator is not None and not callable(record_validator):
            raise ValidationError("Import record validator must be callable")
        with self._lock:
            self._check()
            fernet = self._fernet

        max_bytes = 64 * 1024 * 1024
        source_path = Path(source).expanduser()

        if not hasattr(os, "O_NOFOLLOW"):
            raise ValidationError("Secure import file opening is unavailable")

        flags = os.O_RDONLY | os.O_NOFOLLOW
        fd = None

        try:
            fd = os.open(source_path, flags)
            before = os.fstat(fd)

            if (
                not stat.S_ISREG(before.st_mode)
                or before.st_nlink != 1
                or before.st_size > max_bytes
            ):
                raise ValidationError(
                    "Import file is not an acceptable regular file"
                )

            with os.fdopen(fd, "rb") as stream:
                fd = None
                raw = stream.read(max_bytes + 1)
                after = os.fstat(stream.fileno())

            if (
                len(raw) > max_bytes
                or len(raw) != before.st_size
                or before.st_dev != after.st_dev
                or before.st_ino != after.st_ino
                or before.st_size != after.st_size
                or before.st_mtime_ns != after.st_mtime_ns
                or before.st_ctime_ns != after.st_ctime_ns
            ):
                raise ValidationError(
                    "Import file changed during reading or exceeds the limit"
                )

        except ValidationError:
            raise
        except OSError as exc:
            raise ValidationError(
                "Import file cannot be securely opened or read"
            ) from exc
        finally:
            if fd is not None:
                os.close(fd)

        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError, RecursionError) as exc:
            raise ValidationError("Invalid export file") from exc

        if not isinstance(data, dict) or data.get("format") != (
            "cyhoedduss-smart-memory-export-v1"
        ):
            raise ValidationError("Unsupported export format")

        if not isinstance(source_passphrase, str) or not 10 <= len(source_passphrase) <= 1024:
            raise ValidationError("Source passphrase is invalid")

        records = data.get("records")
        if not isinstance(records, list) or len(records) > 100000:
            raise ValidationError("Invalid export record collection")

        salt_hex = data.get("salt")
        verifier_text = data.get("verifier")
        if (
            not isinstance(salt_hex, str) or len(salt_hex) > 32
            or not isinstance(verifier_text, str) or not 1 <= len(verifier_text) <= 1024
        ):
            raise ValidationError("Invalid export security metadata")

        try:
            salt = bytes.fromhex(salt_hex)
            if len(salt) != 16:
                raise ValueError("Invalid salt length")

            kdf = Scrypt(salt=salt, length=32, n=2**14, r=8, p=1)
            source_fernet = Fernet(
                base64.urlsafe_b64encode(
                    kdf.derive(source_passphrase.encode("utf-8"))
                )
            )
            verifier = source_fernet.decrypt(verifier_text.encode("ascii"))
            if verifier != b"CYHOEDDUSS-SMART-MEMORY-KEY-CHECK":
                raise InvalidToken
        except (KeyError, ValueError, TypeError, UnicodeError, InvalidToken) as exc:
            raise IntegrityError(
                "Export passphrase or verifier is invalid"
            ) from exc

        decoded = []
        validated_records = []
        seen_ids = set()

        for row in records:
            if not isinstance(row, list) or len(row) != 8:
                raise ValidationError("Malformed export record")

            record_id, kind, project_id, thread_id, created_at, updated_at, version, ciphertext = row

            if (
                not isinstance(record_id, str) or not record_id or len(record_id) > 256
                or not isinstance(kind, str) or not kind or len(kind) > 256
                or project_id is not None and (
                    not isinstance(project_id, str)
                    or not project_id.strip()
                    or len(project_id) > 256
                )
                or thread_id is not None and (
                    not isinstance(thread_id, str)
                    or not thread_id.strip()
                    or len(thread_id) > 256
                )
                or not isinstance(created_at, str) or not created_at or len(created_at) > 128
                or not isinstance(updated_at, str) or not updated_at or len(updated_at) > 128
                or isinstance(version, bool) or not isinstance(version, int) or version < 1
                or not isinstance(ciphertext, str)
                or not 1 <= len(ciphertext) <= 2_000_000
            ):
                raise ValidationError("Invalid export record metadata")

            if record_id in seen_ids:
                raise ValidationError("Duplicate record ID in import")
            seen_ids.add(record_id)

            try:
                envelope = json.loads(
                    source_fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
                )
            except (
                InvalidToken, ValueError, AttributeError, UnicodeError,
                RecursionError,
            ) as exc:
                raise IntegrityError("Export authentication failed") from exc

            expected = {
                "record_id": record_id,
                "kind": kind,
                "project_id": project_id,
                "thread_id": thread_id,
                "created_at": created_at,
                "updated_at": updated_at,
                "version": version,
            }

            if (
                not isinstance(envelope, dict)
                or envelope.get("_meta") != expected
                or not isinstance(envelope.get("_payload"), dict)
            ):
                raise IntegrityError("Export metadata authentication failed")

            if _contains_secret_like(envelope["_payload"]):
                raise ValidationError("Imported payload appears to contain credential material")

            try:
                plaintext = json.dumps(
                    envelope,
                    ensure_ascii=False,
                    separators=(",", ":"),
                    allow_nan=False,
                ).encode("utf-8")
            except (TypeError, ValueError, UnicodeError, OverflowError) as exc:
                raise ValidationError("Imported record payload is not valid JSON") from exc
            if len(plaintext) > self.MAX_RECORD_BYTES:
                raise ValidationError("Imported record exceeds the payload size limit")
            token = fernet.encrypt(
                plaintext
            )
            decoded.append((
                record_id, kind, project_id, thread_id,
                created_at, updated_at, version, token
            ))
            validated_records.append({**expected, "payload": envelope["_payload"]})

        # Application-specific validation runs before the destination transaction.
        if record_validator is not None:
            record_validator(validated_records)

        with self._lock:
            self._check()
            with self._conn:
                self._conn.execute("BEGIN IMMEDIATE")
                current_count, current_bytes = self._conn.execute(
                    "SELECT COUNT(*), COALESCE(SUM(length(ciphertext)),0) FROM records"
                ).fetchone()
                new_ids = 0
                projected_bytes = current_bytes
                conflicts = []
                for record in decoded:
                    existing = self._conn.execute(
                        "SELECT length(ciphertext) FROM records WHERE record_id=?",
                        (record[0],),
                    ).fetchone()
                    if existing is None:
                        new_ids += 1
                    else:
                        conflicts.append(record[0])
                        projected_bytes -= existing[0]
                    projected_bytes += len(record[7])
                if conflicts:
                    raise ValidationError(
                        "Import contains record IDs that already exist in the destination"
                    )
                if current_count + new_ids > self.MAX_RECORDS:
                    raise ValidationError("Import would exceed the store record limit")
                if projected_bytes > self.MAX_STORE_BYTES:
                    raise ValidationError("Import would exceed the store data size limit")
                for record in decoded:
                    self._conn.execute(
                        "INSERT INTO records VALUES(?,?,?,?,?,?,?,?)",
                        record,
                    )

    def close(self):
        with self._lock:
            connection = self._conn
            try:
                if connection is not None:
                    connection.close()
            finally:
                self._conn = None
                self._fernet = None

