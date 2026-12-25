"""Local conversation session and encrypted history management."""

from uuid import uuid4

from ..errors import StorageError, ValidationError
from ..models import utc_now
from .encryption import HistoryCipher


def _required_text(value, field, maximum):
    if not isinstance(value, str):
        raise ValidationError(f"{field} harus berupa teks.")
    value = value.strip()
    if not value:
        raise ValidationError(f"{field} tidak boleh kosong.")
    if len(value) > maximum:
        raise ValidationError(f"{field} melebihi batas {maximum} karakter.")
    return value


def _row_dict(row):
    return dict(row) if row is not None else None


class SessionManager:
    """Create, retrieve, list, and delete encrypted provider-bound sessions."""

    def __init__(self, database, vault, cipher=None):
        if database is None or vault is None:
            raise ValidationError(
                "Database dan Vault diperlukan untuk SessionManager."
            )
        self._database = database
        self._cipher = cipher or HistoryCipher(database, vault)
        self._cipher.prepare()

    def create(self, provider, title):
        provider = _required_text(provider, "Provider", 64)
        title = _required_text(title, "Judul sesi", 200)
        encrypted_title = self._cipher.encrypt(title)
        session_id = str(uuid4())
        now = utc_now().isoformat()

        try:
            with self._database.transaction() as db:
                db.execute("""
                    INSERT INTO conversations
                    (id, provider, title, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                """, (session_id, provider, encrypted_title, now, now))
        except Exception as exc:
            raise StorageError("Gagal membuat sesi percakapan.") from exc

        return self.get(session_id)

    def get(self, session_id):
        session_id = _required_text(session_id, "ID sesi", 64)
        with self._database.connection() as db:
            db.row_factory = __import__("sqlite3").Row
            row = db.execute(
                "SELECT * FROM conversations WHERE id = ?",
                (session_id,),
            ).fetchone()

        result = _row_dict(row)
        if result is not None:
            result["title"] = self._cipher.decrypt(result["title"])
        return result

    def list_sessions(self, limit=50):
        if not isinstance(limit, int) or isinstance(limit, bool):
            raise ValidationError("Batas riwayat harus berupa bilangan bulat.")
        if not 1 <= limit <= 100:
            raise ValidationError("Batas riwayat harus antara 1 dan 100.")

        with self._database.connection() as db:
            db.row_factory = __import__("sqlite3").Row
            rows = db.execute("""
                SELECT c.*,
                    (SELECT COUNT(*) FROM messages m
                     WHERE m.conversation_id = c.id) AS message_count
                FROM conversations c
                ORDER BY c.updated_at DESC, c.id DESC
                LIMIT ?
            """, (limit,)).fetchall()

        results = [_row_dict(row) for row in rows]
        for item in results:
            item["title"] = self._cipher.decrypt(item["title"])
        return results

    def rename(self, session_id, title):
        session_id = _required_text(session_id, "ID sesi", 64)
        title = _required_text(title, "Judul sesi", 200)
        encrypted_title = self._cipher.encrypt(title)
        now = utc_now().isoformat()

        try:
            with self._database.transaction() as db:
                cursor = db.execute(
                    "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                    (encrypted_title, now, session_id),
                )
                if cursor.rowcount == 0:
                    raise ValidationError("Sesi percakapan tidak ditemukan.")
        except ValidationError:
            raise
        except Exception as exc:
            raise StorageError("Gagal mengubah judul sesi percakapan.") from exc

        return self.get(session_id)

    def delete(self, session_id):
        session_id = _required_text(session_id, "ID sesi", 64)
        try:
            with self._database.transaction() as db:
                cursor = db.execute(
                    "DELETE FROM conversations WHERE id = ?",
                    (session_id,),
                )
                return cursor.rowcount > 0
        except Exception as exc:
            raise StorageError("Gagal menghapus sesi percakapan.") from exc


class HistoryManager:
    """Persist and retrieve encrypted user/assistant messages."""

    def __init__(self, database, vault, cipher=None):
        if database is None or vault is None:
            raise ValidationError(
                "Database dan Vault diperlukan untuk HistoryManager."
            )
        self._database = database
        self._cipher = cipher or HistoryCipher(database, vault)
        self._cipher.prepare()

    def add_exchange(
        self,
        conversation_id,
        user_content,
        assistant_content,
        provider,
        model,
        *,
        allow_cross_provider=False,
    ):
        conversation_id = _required_text(
            conversation_id, "ID sesi", 64
        )
        user_content = _required_text(user_content, "Pesan pengguna", 32000)
        assistant_content = _required_text(
            assistant_content, "Jawaban assistant", 64000
        )
        provider = _required_text(provider, "Provider", 64)
        model = _required_text(model, "Model", 128)

        encrypted_user = self._cipher.encrypt(user_content)
        encrypted_assistant = self._cipher.encrypt(assistant_content)
        now = utc_now().isoformat()

        try:
            with self._database.transaction() as db:
                session = db.execute(
                    "SELECT provider FROM conversations WHERE id = ?",
                    (conversation_id,),
                ).fetchone()
                if session is None:
                    raise ValidationError("Sesi percakapan tidak ditemukan.")
                if not allow_cross_provider and session[0] != provider:
                    raise ValidationError(
                        "Provider pesan tidak sesuai dengan provider sesi."
                    )

                db.execute("""
                    INSERT INTO messages
                    (id, conversation_id, role, content, provider, model, created_at)
                    VALUES (?, ?, 'user', ?, ?, ?, ?)
                """, (str(uuid4()), conversation_id, encrypted_user,
                      provider, model, now))
                db.execute("""
                    INSERT INTO messages
                    (id, conversation_id, role, content, provider, model, created_at)
                    VALUES (?, ?, 'assistant', ?, ?, ?, ?)
                """, (str(uuid4()), conversation_id, encrypted_assistant,
                      provider, model, now))
                db.execute("""
                    UPDATE conversations SET updated_at = ?
                    WHERE id = ?
                """, (now, conversation_id))
        except ValidationError:
            raise
        except Exception as exc:
            raise StorageError("Gagal menyimpan riwayat percakapan.") from exc

        return self.get_messages(conversation_id)

    def get_messages(self, conversation_id):
        conversation_id = _required_text(
            conversation_id, "ID sesi", 64
        )
        with self._database.connection() as db:
            db.row_factory = __import__("sqlite3").Row
            rows = db.execute("""
                SELECT id, conversation_id, role, content,
                       provider, model, created_at
                FROM messages
                WHERE conversation_id = ?
                ORDER BY created_at, rowid
            """, (conversation_id,)).fetchall()

        results = [_row_dict(row) for row in rows]
        for item in results:
            item["content"] = self._cipher.decrypt(item["content"])
        return results

    def get_context(self, conversation_id, limit=20):
        """Return recent decrypted role/content pairs for prompt reconstruction."""
        if not isinstance(limit, int) or isinstance(limit, bool):
            raise ValidationError("Batas konteks harus berupa bilangan bulat.")
        if not 1 <= limit <= 100:
            raise ValidationError("Batas konteks harus antara 1 dan 100.")
        messages = self.get_messages(conversation_id)
        return [
            {"role": item["role"], "content": item["content"]}
            for item in messages[-limit:]
        ]

    def search_messages(self, query, *, limit=20, session_limit=50):
        import re as _re
        import sqlite3 as _sqlite3

        query = _required_text(query, "Kata kunci pencarian", 200).casefold()
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
            raise ValidationError("Batas hasil pencarian tidak valid.")

        _stopwords = {
            "yang", "dan", "atau", "di", "ke", "dari", "untuk", "dengan",
            "ini", "itu", "pada", "saat", "ada", "bisa", "juga", "saya",
            "the", "and", "for", "with", "from", "of", "in", "on", "to",
        }
        raw_tokens = [t for t in _re.findall(r"[a-z0-9]+", query) if len(t) >= 2]
        filtered = [t for t in raw_tokens if t not in _stopwords]
        tokens = list(dict.fromkeys(filtered or raw_tokens))

        with self._database.connection() as db:
            db.row_factory = _sqlite3.Row
            sessions = db.execute(
                "SELECT id, title, updated_at FROM conversations ORDER BY updated_at DESC LIMIT ?",
                (session_limit,),
            ).fetchall()
            scored = []
            for sess in sessions:
                sess_id = sess["id"]
                sess_title = self._cipher.decrypt(sess["title"])
                title_cf = sess_title.casefold()
                title_exact = query in title_cf
                rows = db.execute(
                    "SELECT rowid, role, content, provider, model, created_at FROM messages "
                    "WHERE conversation_id = ? ORDER BY created_at DESC, rowid DESC",
                    (sess_id,),
                ).fetchall()
                for row in rows:
                    content = self._cipher.decrypt(row["content"])
                    content_cf = content.casefold()
                    content_exact = query in content_cf

                    if content_exact or title_exact:
                        score = (3.0 if content_exact else 0.0) + (2.0 if title_exact else 0.0)
                    elif tokens:
                        combined = content_cf + " " + title_cf
                        if not all(tok in combined for tok in tokens):
                            continue
                        score = sum(
                            (1.0 if tok in content_cf else 0.0)
                            + (0.5 if tok in title_cf else 0.0)
                            for tok in tokens
                        )
                    else:
                        continue

                    scored.append((
                        score,
                        row["created_at"] or "",
                        row["rowid"] or 0,
                        {
                            "session_id": sess_id,
                            "session_title": sess_title,
                            "role": row["role"],
                            "content": content,
                            "provider": row["provider"],
                            "model": row["model"],
                            "created_at": row["created_at"],
                        },
                    ))
            scored.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
            return [item[3] for item in scored[:limit]]

    def latest_model(self, conversation_id):
        conversation_id = _required_text(
            conversation_id, "ID sesi", 64
        )
        with self._database.connection() as db:
            row = db.execute("""
                SELECT model FROM messages
                WHERE conversation_id = ?
                ORDER BY created_at DESC, rowid DESC LIMIT 1
            """, (conversation_id,)).fetchone()
        return row[0] if row else None
