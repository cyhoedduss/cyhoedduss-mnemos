import sqlite3
from pathlib import Path

from cyhoedduss.history.manager import HistoryManager


class _FakeCipher:
    def prepare(self) -> None:
        pass

    def encrypt(self, s: str) -> str:
        return "enc:" + s

    def decrypt(self, s: str) -> str:
        return s[4:] if s.startswith("enc:") else s


class _FakeDB:
    def __init__(self, path: Path):
        self.path = path
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE conversations (id TEXT PRIMARY KEY, title TEXT, updated_at TEXT)")
            db.execute(
                "CREATE TABLE messages ("
                "conversation_id TEXT, role TEXT, content TEXT, provider TEXT, model TEXT, created_at TEXT)"
            )
            db.commit()

    def connection(self):
        return sqlite3.connect(self.path)


def test_history_search_multiword_and_relevance(tmp_path):
    db = _FakeDB(tmp_path / "hist.db")
    cipher = _FakeCipher()
    with db.connection() as conn:
        conn.execute(
            "INSERT INTO conversations VALUES (?, ?, ?)",
            ("s1", cipher.encrypt("Catatan Groq"), "2026-12-25T10:00:00"),
        )
        conn.execute(
            "INSERT INTO conversations VALUES (?, ?, ?)",
            ("s2", cipher.encrypt("Topik Lain"), "2026-12-26T10:00:00"),
        )
        conn.execute(
            "INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?)",
            ("s1", "user", cipher.encrypt("Cara atasi rate limit di provider groq saat kuota habis"), "groq", "m1", "2026-12-25T10:00:01"),
        )
        conn.execute(
            "INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?)",
            ("s1", "assistant", cipher.encrypt("Gunakan jeda retry dan pindah ke openrouter."), "groq", "m1", "2026-12-25T10:00:02"),
        )
        conn.execute(
            "INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?)",
            ("s2", "user", cipher.encrypt("Diskusi resep kopi V60 dan suhu air."), "gemini", "m2", "2026-12-26T10:00:01"),
        )
        conn.execute(
            "INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?)",
            ("s2", "assistant", cipher.encrypt("Solusi limit groq bisa pakai fallback otomatis."), "gemini", "m2", "2026-12-26T10:00:02"),
        )
        conn.commit()

    hm = HistoryManager(db, vault=object(), cipher=cipher)

    res = hm.search_messages("limit groq")
    assert len(res) == 2
    assert "Solusi limit groq" in res[0]["content"]
    assert "rate limit di provider groq" in res[1]["content"]

    res2 = hm.search_messages("kuota di groq")
    assert len(res2) == 1
    assert "rate limit di provider groq" in res2[0]["content"]

    res3 = hm.search_messages("catatan retry")
    assert len(res3) == 1
    assert "jeda retry" in res3[0]["content"]

    assert hm.search_messages("groq kopi") == []
