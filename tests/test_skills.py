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
    for expected in (
        "riset-web-terverifikasi",
        "tinjau-kode-dan-bug",
        "ringkas-dokumen-storage",
        "susun-rencana-harian",
        "buat-draf-pesan-profesional",
    ):
        assert expected in names
        spec = sm.get(expected)
        assert spec.builtin is True

    for fn in (
        lambda: sm.create("riset-web-terverifikasi", "ubah", "ubah", overwrite=True),
        lambda: sm.propose("tinjau-kode-dan-bug", "ubah", "ubah"),
        lambda: sm.delete("susun-rencana-harian"),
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
