from pathlib import Path
import tempfile

from cyhoedduss.app import NexusApplication
from cyhoedduss.commands import CommandProcessor
from cyhoedduss.config import ConfigManager
from cyhoedduss.core import CoreEngine
from cyhoedduss.errors import ValidationError
from cyhoedduss.models import ProviderResponse
from cyhoedduss.skills import SkillManager
from cyhoedduss.storage.database import SQLiteDatabase
from cyhoedduss.vault_session import VaultSessionManager


def test_skill_manager_crud_and_approval(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_skill_manager_crud_and_approval(Path(td))

    sm = SkillManager(tmp_path / "skills")
    spec = sm.create("review-kode", "Review kode Python", "1. Cek bug\n2. Cek keamanan")
    assert spec.path.name == "SKILL.md"
    assert spec.path.exists()

    listed = sm.list_skills()
    assert len(listed) == 1 and listed[0].name == "review-kode"
    assert "Review kode Python" in sm.format_catalog()
    assert "Cek bug" in sm.format_active_instruction("review-kode")

    cand = sm.propose("deploy-termux", "Langkah deploy Termux", "Jalankan pytest lalu git push.")
    assert len(sm.pending()) == 1
    try:
        sm.get("deploy-termux")
        assert False, "Skill belum disetujui seharusnya belum ada di disk"
    except ValidationError:
        pass

    approved = sm.approve(cand.candidate_id)
    assert approved.name == "deploy-termux"
    assert sm.pending() == ()
    assert sm.get("deploy-termux").body == "Jalankan pytest lalu git push."

    try:
        sm.create("../escape", "desc", "body")
        assert False, "Slug tidak valid harus ditolak"
    except ValidationError:
        pass


def test_skill_commands_and_agent_progressive_disclosure(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_skill_commands_and_agent_progressive_disclosure(Path(td))

    cp = CommandProcessor()
    assert cp.parse("/skill").args == ("list",)
    assert cp.parse("/skill create sop-test|Deskripsi|Langkah 1").args == (
        "create",
        "sop-test|Deskripsi|Langkah 1",
    )
    assert cp.parse("/skill use 1").args == ("use", "1")
    assert cp.parse("/skill approve 1").args == ("approve", "1")

    class SkillLoopAdapter:
        provider_id = "skill_ai"
        requires_credentials = False

        def __init__(self):
            self.calls = 0
            self.seen_systems = []

        async def send(self, request):
            self.calls += 1
            self.seen_systems.append(request.system_instruction or "")
            if self.calls == 1:
                assert "[CYHOEDDUSS ACTIVE SKILL: sop-review]" in (request.system_instruction or "")
                return ProviderResponse(
                    provider="skill_ai",
                    model=request.model,
                    content="Review selesai sesuai SOP.",
                )
            if self.calls == 2:
                assert "sop-review: Review singkat" in (request.system_instruction or "")
                return ProviderResponse(
                    provider="skill_ai",
                    model=request.model,
                    content='{"tool_call": {"name": "skill_propose", "arguments": {"name": "catatan-rilis", "description": "Format rilis", "instructions": "Tulis poin perubahan."}}}',
                )
            assert "antrean persetujuan" in request.message
            return ProviderResponse(
                provider="skill_ai",
                model=request.model,
                content="Usulan skill sudah diajukan.",
            )

    phrase = "correct horse battery staple"
    vault = VaultSessionManager(tmp_path / "vault.json")
    vault.initialize(phrase, phrase)
    engine = CoreEngine(vault_session_manager=vault)
    adapter = SkillLoopAdapter()
    engine.register_provider(adapter)
    output = []
    app = NexusApplication(
        input_fn=lambda _: "",
        secret_fn=lambda _: "",
        output=output.append,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        database=SQLiteDatabase(tmp_path / "nexus.db"),
        color=False,
    )
    app.handle_line("/provider select skill_ai")
    app.handle_line("/model select m1")
    app.handle_line("/skill create sop-review|Review singkat|1. Cek error\n2. Cek test")
    app.handle_line("/skill list")
    assert any("sop-review" in line for line in output)

    app.handle_line("/skill use 1")
    app.handle_line("Tolong review")
    assert adapter.calls == 1

    app.handle_line("/skill clear")
    app.handle_line("/agent on")
    app.handle_line("Buatkan skill catatan rilis")
    assert adapter.calls == 3

    output.clear()
    app.handle_line("/skill pending")
    assert any("catatan-rilis" in line for line in output)
    app.handle_line("/skill approve 1")
    assert app.skill_manager.get("catatan-rilis").body == "Tulis poin perubahan."


def test_builtin_skills_present_and_readonly(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_builtin_skills_present_and_readonly(Path(td))

    sm = SkillManager(tmp_path / "skills", include_builtins=True)
    names = [s.name for s in sm.list_skills()]
    expected_builtins = (
        "riset-web-terverifikasi",
        "cari-konteks-lama",
        "otomasi-skrip-python",
        "debug-dan-audit-kode",
        "edit-bedah-file",
        "olah-dokumen-storage",
        "rapikan-struktur-storage",
        "baca-hemat-token",
        "cadangkan-sebelum-ubah",
        "rencana-eksekusi-bertahap",
        "bandingkan-opsi-paralel",
        "diagnosa-sistem-lokal",
    )
    assert len(expected_builtins) == 12
    for expected in expected_builtins:
        assert expected in names
        spec = sm.get(expected)
        assert spec.builtin is True

    for fn in (
        lambda: sm.create("riset-web-terverifikasi", "ubah", "ubah", overwrite=True),
        lambda: sm.propose("debug-dan-audit-kode", "ubah", "ubah"),
        lambda: sm.delete("rencana-eksekusi-bertahap"),
    ):
        try:
            fn()
            assert False, "Skill bawaan seharusnya tidak bisa diubah atau dihapus"
        except ValidationError:
            pass


def test_skill_nudge_0_token_rules(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_skill_nudge_0_token_rules(Path(td))

    vault = VaultSessionManager(tmp_path / "vault.json")
    engine = CoreEngine(vault_session_manager=vault)
    app = NexusApplication(
        input_fn=lambda _: "",
        secret_fn=lambda _: "",
        output=lambda _: None,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        database=SQLiteDatabase(tmp_path / "nexus.db"),
        color=False,
    )

    ev = app._evaluate_skill_nudge
    ragam = [{"tool": f"tool_{i}"} for i in range(5)]

    # Overhead muat_tool tidak dihitung ke ambang 5
    app._turn_tool_log = [{"tool": f"t{i}"} for i in range(4)] + [{"tool": "muat_tool"}]
    assert ev("Selesai") is None

    # Satu jenis tool berulang tidak memicu
    app._turn_tool_log = [{"tool": "web_fetch"}] * 6
    assert ev("Selesai") is None

    # Alur beragam memicu satu baris, lalu jeda 10 giliran
    app._turn_tool_log = ragam
    nudge = ev("Selesai")
    assert nudge and "5 langkah tool" in nudge and "\n" not in nudge
    for _ in range(10):
        assert ev("Selesai") is None
    assert ev("Selesai") is not None

    # Maksimal 2 per sesi
    app._skill_nudge_cooldown = 0
    assert ev("Selesai") is None

    # skill_propose mengisi jeda penuh
    app._skill_nudge_count = 0
    app._turn_tool_log = ragam + [{"tool": "skill_propose"}]
    assert ev("Selesai") is None
    assert app._skill_nudge_cooldown == 10

    # Guard: Agent OFF, respons kosong, skill manual aktif
    app._skill_nudge_cooldown = 0
    app._turn_tool_log = ragam
    assert ev("Selesai", ran_agent=False) is None
    assert ev("   ") is None
    app._active_skill_name = "riset-web-terverifikasi"
    assert ev("Selesai") is None


def test_skill_nudge_reset_on_new(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_skill_nudge_reset_on_new(Path(td))

    vault = VaultSessionManager(tmp_path / "vault.json")
    app = NexusApplication(
        input_fn=lambda _: "",
        secret_fn=lambda _: "",
        output=lambda _: None,
        engine=CoreEngine(vault_session_manager=vault),
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        database=SQLiteDatabase(tmp_path / "nexus.db"),
        color=False,
    )
    app._skill_nudge_cooldown = 7
    app._skill_nudge_count = 2
    app.handle_line("/new")
    assert app._skill_nudge_cooldown == 0
    assert app._skill_nudge_count == 0


def test_skill_pending_labels_baru_and_timpa(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_skill_pending_labels_baru_and_timpa(Path(td))

    output = []
    vault = VaultSessionManager(tmp_path / "vault.json")
    app = NexusApplication(
        input_fn=lambda _: "",
        secret_fn=lambda _: "",
        output=output.append,
        engine=CoreEngine(vault_session_manager=vault),
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        database=SQLiteDatabase(tmp_path / "nexus.db"),
        color=False,
    )
    app.skill_manager.create("alur-lama", "Versi lama", "1. Langkah lama")
    app.skill_manager.propose("alur-baru", "Skill baru", "1. Langkah baru")
    app.skill_manager.propose("alur-lama", "Versi baru", "1. Langkah baru")

    output.clear()
    app.handle_line("/skill pending")
    assert any("[BARU] alur-baru" in line for line in output)
    assert any("[TIMPA] alur-lama" in line for line in output)


def test_skill_nudge_toggle_on_off(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_skill_nudge_toggle_on_off(Path(td))

    from cyhoedduss.commands import CommandProcessor

    cp = CommandProcessor()
    assert cp.parse("/skill nudge").args == ("nudge", "status")
    assert cp.parse("/skill nudge off").args == ("nudge", "off")
    assert cp.parse("/skill nudge on").args == ("nudge", "on")

    vault = VaultSessionManager(tmp_path / "vault.json")
    engine = CoreEngine(vault_session_manager=vault)
    app = NexusApplication(
        input_fn=lambda _: "",
        secret_fn=lambda _: "",
        output=lambda _t: None,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        database=SQLiteDatabase(tmp_path / "nexus.db"),
        color=False,
    )
    assert app._is_skill_nudge_enabled() is True

    app._turn_tool_log = [
        {"tool": "web_search"}, {"tool": "read_url"},
        {"tool": "read_storage_file"}, {"tool": "web_search"}, {"tool": "read_url"},
    ]
    app._handle_skill_command(("nudge", "off"))
    assert app._is_skill_nudge_enabled() is False
    assert app._evaluate_skill_nudge("Selesai.", ran_agent=True) is None

    app._handle_skill_command(("nudge", "on"))
    assert app._is_skill_nudge_enabled() is True
    nudge = app._evaluate_skill_nudge("Selesai.", ran_agent=True)
    assert nudge is not None and "💡" in nudge


def test_skill_propose_rejects_similar_to_builtin_and_custom(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_skill_propose_rejects_similar_to_builtin_and_custom(Path(td))

    sm = SkillManager(tmp_path / "skills", include_builtins=True)

    for bad_name, bad_desc in (
        ("riset-web", "Cari berita terbaru dan cek sumber utama di web."),
        ("audit-kode-python", "Review kode dan temukan bug serta edge case keamanan."),
        ("rapikan-folder-storage", "Merapikan, memindahkan, dan menghapus file di cyhoedduss-storage."),
    ):
        try:
            sm.propose(bad_name, bad_desc, "1. Langkah contoh.")
            assert False, f"Seharusnya ditolak karena mirip bawaan: {bad_name}"
        except ValidationError as exc:
            assert "terlalu mirip" in str(exc)

    cand = sm.propose(
        "konversi-resep-kopi",
        "Menghitung rasio seduh kopi manual V60, AeroPress, dan French Press berdasarkan berat biji.",
        "1. Tanya metode seduh dan gram biji kopi.\n2. Hitung rasio air dan suhu.\n3. Sajikan jadwal tuang ringkas.",
    )
    assert cand.name == "konversi-resep-kopi"
    sm.approve(cand.candidate_id)

    upd = sm.propose(
        "konversi-resep-kopi",
        "Menghitung rasio seduh kopi manual dan jadwal tuang berdasarkan metode.",
        "1. Hitung rasio air dan gram kopi.\n2. Tampilkan suhu dan waktu seduh.",
    )
    assert upd.name == "konversi-resep-kopi"

    try:
        sm.propose(
            "rasio-seduh-kopi",
            "Menghitung rasio seduh kopi manual V60 dan AeroPress berdasarkan berat biji.",
            "1. Hitung air.",
        )
        assert False, "Seharusnya ditolak karena mirip skill custom"
    except ValidationError as exc:
        assert "terlalu mirip" in str(exc)


def test_max_total_skills_25_keeps_pending_and_overwrite(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_max_total_skills_25_keeps_pending_and_overwrite(Path(td))

    from cyhoedduss.skills import MAX_TOTAL_SKILLS

    assert MAX_TOTAL_SKILLS == 25
    sm = SkillManager(tmp_path / "skills", include_builtins=True)
    assert len(sm.list_skills()) == 12

    topics = (
        ("resep-kopi", "Rasio seduh manual V60 dan AeroPress berdasarkan gram biji."),
        ("jadwal-tanam", "Kalender penyiraman dan pemupukan hidroponik selada rumahan."),
        ("kalkulator-akuarium", "Menghitung volume tangki ikan hias dan dosis penjernih air."),
        ("panduan-gitar", "Progresi akor dan pola genjrengan akustik pemula."),
        ("servis-sepeda", "Checklist perawatan rantai, rem, dan tekanan ban sepeda lipat."),
        ("manajemen-pantry", "Rotasi tanggal kedaluwarsa bahan dapur kering dan bumbu."),
        ("ekspor-subtitle", "Membersihkan timestamp dan format file SRT terjemahan video."),
        ("catatan-olahraga", "Pola repetisi beban tubuh dan istirahat mingguan."),
        ("inventaris-buku", "Mengelompokkan koleksi novel berdasarkan penulis dan rak."),
        ("rangkai-origami", "Urutan lipatan kertas origami bangau dan kotak mini."),
        ("arsip-foto", "Penamaan kronologis album liburan berdasarkan bulan dan kota."),
        ("pantau-baterai", "Mencatat siklus pengisian daya laptop dan tips awet baterai."),
        ("glosarium-musik", "Istilah tempo, dinamika, dan tangga nada klasik."),
    )
    for slug, desc in topics:
        sm.create(slug, desc, "1. Ikuti langkah.")
    assert len(sm.list_skills()) == 25

    try:
        sm.create("pola-rajut", "Menghitung tusukan benang rajut syal musim dingin.", "1. Hitung rantai.")
        assert False, "Seharusnya ditolak karena sudah 25/25"
    except ValidationError as exc:
        assert "25/25" in str(exc)

    updated = sm.create("resep-kopi", "Rasio seduh manual V60 versi baru.", "1. Timbang biji.", overwrite=True)
    assert updated.description == "Rasio seduh manual V60 versi baru."

    cand = sm.propose(
        "pola-rajut",
        "Menghitung tusukan benang rajut syal dan kupluk wol.",
        "1. Hitung rantai awal.",
    )
    assert len(sm.pending()) == 1

    try:
        sm.approve(cand.candidate_id)
        assert False, "Approve [BARU] seharusnya ditolak saat 25/25"
    except ValidationError as exc:
        assert "25/25" in str(exc)

    sm.delete("glosarium-musik")
    approved = sm.approve(cand.candidate_id)
    assert approved.name == "pola-rajut"
    assert len(sm.list_skills()) == 25


def test_skill_pending_dedup_and_telegram_aliases(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_skill_pending_dedup_and_telegram_aliases(Path(td))

    from cyhoedduss.telegram_bot.client import _EXACT_COMMAND_MAP, translate_telegram_command

    assert translate_telegram_command("/skill_nudge") == ("/skill nudge status", None)
    assert translate_telegram_command("/skill_nudge on") == ("/skill nudge on", None)
    assert translate_telegram_command("/skill_nudge off") == ("/skill nudge off", None)
    assert translate_telegram_command("/skill_nudge_on") == ("/skill nudge on", None)
    assert translate_telegram_command("/skill_nudge_off") == ("/skill nudge off", None)

    assert _EXACT_COMMAND_MAP["/skill_nudge"] == "/skill nudge status"
    assert _EXACT_COMMAND_MAP["/skill_nudge_on"] == "/skill nudge on"
    assert _EXACT_COMMAND_MAP["/skill_nudge_off"] == "/skill nudge off"

    sm = SkillManager(tmp_path / "skills", include_builtins=True)
    sm.propose(
        "resep-kopi-manual",
        "Menghitung rasio seduh kopi V60 dan AeroPress berdasarkan gram biji.",
        "1. Hitung rasio air.",
    )
    try:
        sm.propose(
            "resep-kopi-manual",
            "Menghitung rasio seduh kopi V60 dan AeroPress.",
            "1. Hitung air.",
        )
        assert False, "Duplikat slug di pending seharusnya ditolak"
    except ValidationError as exc:
        assert "sudah ada di antrean" in str(exc)

    try:
        sm.propose(
            "rasio-seduh-kopi",
            "Menghitung rasio seduh kopi V60 dan AeroPress berdasarkan gram biji.",
            "1. Hitung air.",
        )
        assert False, "Usulan mirip di pending seharusnya ditolak"
    except ValidationError as exc:
        assert "usulan tertunda" in str(exc)


def test_agent_prompt_includes_core_safety_rules():
    from cyhoedduss.agent_loop import ToolRegistry, ToolSpec

    reg = ToolRegistry()
    reg.register(ToolSpec(name="dummy", description="d", parameters={}, handler=lambda _a: "ok"))
    prompt = reg.format_prompt()
    assert "Jika target tidak jelas dan tindakannya sulit dibatalkan, tanyakan dulu." in prompt
    assert "Jangan menyatakan berhasil tanpa bukti dari hasil tool terbaru." in prompt


def test_active_skill_persists_across_restart(tmp_path):
    from cyhoedduss.app import NexusApplication
    from cyhoedduss.config import ConfigManager
    from cyhoedduss.core import CoreEngine

    cfg_path = tmp_path / "config.json"
    app1 = NexusApplication(
        input_fn=lambda _: "",
        secret_fn=lambda _: "",
        output=lambda _m: None,
        engine=CoreEngine(),
        config=ConfigManager(cfg_path),
        color=False,
    )
    app1.handle_line("/skill use baca-hemat-token")
    assert app1._active_skill_name == "baca-hemat-token"

    app2 = NexusApplication(
        input_fn=lambda _: "",
        secret_fn=lambda _: "",
        output=lambda _m: None,
        engine=CoreEngine(),
        config=ConfigManager(cfg_path),
        color=False,
    )
    assert app2._active_skill_name == "baca-hemat-token"

    app2.handle_line("/skill clear")
    app3 = NexusApplication(
        input_fn=lambda _: "",
        secret_fn=lambda _: "",
        output=lambda _m: None,
        engine=CoreEngine(),
        config=ConfigManager(cfg_path),
        color=False,
    )
    assert app3._active_skill_name is None
