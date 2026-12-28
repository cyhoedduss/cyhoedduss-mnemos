from cyhoedduss_smart_memory.engine import SmartMemory


def test_auto_save_updates_on_polarity_contradiction(tmp_path):
    sm = SmartMemory(tmp_path / "sm.db", "correct horse battery staple")
    try:
        r1 = sm.auto_save_memories("Saya lebih suka mode gelap.")
        assert len(r1) == 1
        mid = r1[0]["memory_id"]
        assert r1[0]["action"] == "created"

        r2 = sm.auto_save_memories("Saya lebih suka tidak pakai mode gelap.")
        assert len(r2) == 1
        assert r2[0]["memory_id"] == mid
        assert r2[0]["action"] == "updated"
        assert r2[0]["old_content"] == "Saya lebih suka mode gelap."
        assert len(sm.all_memories()) == 1

        # Riwayat tetap bisa dipulihkan
        assert sm.has_memory_history(mid) is True
        restored = sm.restore_memory(mid)
        assert restored == "Saya lebih suka mode gelap."
    finally:
        sm.close()


def test_auto_save_updates_negative_to_positive_reversal(tmp_path):
    sm = SmartMemory(tmp_path / "sm.db", "correct horse battery staple")
    try:
        r1 = sm.auto_save_memories("Mulai sekarang jangan gunakan emoji panjang.")
        assert len(r1) == 1
        mid = r1[0]["memory_id"]

        r2 = sm.auto_save_memories("Mulai sekarang gunakan emoji panjang.")
        assert len(r2) == 1
        assert r2[0]["memory_id"] == mid
        assert r2[0]["action"] == "updated"
        assert len(sm.all_memories()) == 1
    finally:
        sm.close()


def test_auto_save_keeps_distinct_same_polarity_rules(tmp_path):
    sm = SmartMemory(tmp_path / "sm.db", "correct horse battery staple")
    try:
        sm.auto_save_memories("Mulai sekarang jangan pernah hapus file backup proyek")
        sm.auto_save_memories("Mulai sekarang jangan pernah hapus file log proyek")
        assert len(sm.all_memories()) == 2
    finally:
        sm.close()


def test_retrieve_includes_updated_at(tmp_path):
    sm = SmartMemory(tmp_path / "sm.db", "correct horse battery staple")
    try:
        sm.auto_save_memories("Saya lebih suka penjelasan singkat dan jelas.")
        items = sm.retrieve("penjelasan singkat", limit=5)
        assert len(items) >= 1
        assert isinstance(items[0].get("updated_at"), str)
        assert len(items[0]["updated_at"]) >= 10
    finally:
        sm.close()


def test_auto_save_blocks_pasted_and_quoted_third_party_text(tmp_path):
    sm = SmartMemory(tmp_path / "sm.db", "correct horse battery staple")
    try:
        samples = [
            "Tolong ringkas pesan ini:\nMulai sekarang kita pakai format bahasa Inggris saja.",
            "Pesan diteruskan:\nSaya lebih suka laporan dalam bentuk tabel.",
            "> Mulai sekarang semua catatan harus ditulis dalam bahasa Inggris.",
            '"Saya lebih suka mode terang di semua layar."',
            "Kata dia mulai sekarang pakai format ringkas saja.",
            "Tolong baca teks berikut:\n```\nMulai sekarang gunakan indentasi 2 spasi.\n```",
        ]
        for text in samples:
            assert sm.auto_save_memories(text) == [], text

        # Pernyataan normal milik user sendiri tetap tersimpan
        saved = sm.auto_save_memories("Saya lebih suka penjelasan singkat dan jelas.")
        assert len(saved) == 1
    finally:
        sm.close()
