import asyncio

from cyhoedduss.permission_policy import ContextTaintState
from cyhoedduss.telegram_bot.client import TelegramBotClient
from cyhoedduss_smart_memory.engine import SmartMemory


def test_secrets_not_auto_saved(tmp_path):
    sm = SmartMemory(tmp_path / "sm.db", "correct horse battery staple")
    try:
        for text in (
            "Mulai sekarang token: Xy9kQ2mNp81xx",
            "Mulai sekarang pin: 482913 ya",
            "Preferensi saya kata sandi wifi rumah123abc",
            "Mulai sekarang gsk_abcdefghij1234567890XYZ dipakai",
            "Mulai sekarang kartu 4111 1111 1111 1111",
            "Mulai sekarang 123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw bot",
        ):
            assert sm.auto_save_memories(text) == [], text
        assert len(sm.auto_save_memories("Mulai sekarang proyek harus hemat token.")) == 1
    finally:
        sm.close()


def test_auto_save_never_overwrites(tmp_path):
    sm = SmartMemory(tmp_path / "sm.db", "correct horse battery staple")
    try:
        sm.auto_save_memories("Mulai sekarang jangan pernah hapus file backup proyek")
        sm.auto_save_memories("Mulai sekarang jangan pernah hapus file log proyek")
        assert len(sm.all_memories()) == 2
    finally:
        sm.close()


def test_reset_session_clears_memory_flag():
    taint = ContextTaintState(memory_in_context=True)
    taint.reset_session()
    assert taint.memory_in_context is False


def test_drain_backlog_returns_next_offset():
    seen = {}

    class Fake(TelegramBotClient):
        def __init__(self):
            pass

        async def get_updates(self, *, offset=None, timeout=25):
            seen["offset"] = offset
            return [{"update_id": 41}]

    assert asyncio.run(Fake().drain_backlog()) == 42
    assert seen["offset"] == -1
