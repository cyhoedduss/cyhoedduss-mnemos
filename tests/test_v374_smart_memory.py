from cyhoedduss_smart_memory.engine import SmartMemory


def test_auto_save_filters_secrets_questions_and_transient(tmp_path):
    sm = SmartMemory(tmp_path / "sm.db", "correct horse battery staple")
    try:
        blocked = [
            "Saya lebih suka password saya rahasia123",
            "Mulai sekarang gunakan api_key sk-1234567890abcdef",
            "Apa preferensi saya sebelumnya?",
            "Saya lebih suka pakai ini hari ini saja",
            "Saya lebih suka https://example.com/docs",
            "Saya lebih suka `python3`",
            "pendek",
        ]
        for text in blocked:
            assert sm.auto_save_memories(text, role="user", source_ref="s1") == []

        assert sm.auto_save_memories("Saya lebih suka mode gelap.", role="assistant", source_ref="s1") == []

        # Pesan campuran: kalimat rahasia dilewati, keputusan tetap tersimpan
        saved = sm.auto_save_memories(
            "Mulai sekarang pakai api_key sk-1234567890abcdef. Saya memutuskan pakai SQLite untuk penyimpanan lokal.",
            role="user",
            source_ref="s1",
        )
        assert len(saved) == 1
        assert saved[0]["category"] == "decision"
    finally:
        sm.close()


def test_delete_session_keeps_long_term_memory_and_restore(tmp_path):
    sm = SmartMemory(tmp_path / "sm.db", "correct horse battery staple")
    try:
        res = sm.auto_save_memories(
            "Saya lebih suka penjelasan singkat dan jelas.",
            role="user",
            source_ref="sess_x",
        )
        assert len(res) == 1
        mid = res[0]["memory_id"]

        sm.get_or_create_history_thread("sess_x", "Judul awal")
        assert sm.delete_history_thread("sess_x") is True
        assert sm.get_history_thread("sess_x") is None
        assert len(sm.all_memories()) == 1

        sm.update_memory(mid, "Saya lebih suka penjelasan panjang dan detail.", approved=True)
        assert sm.has_memory_history(mid) is True
        restored = sm.restore_memory(mid)
        assert restored == "Saya lebih suka penjelasan singkat dan jelas."
        assert sm.has_memory_history(mid) is False
    finally:
        sm.close()
