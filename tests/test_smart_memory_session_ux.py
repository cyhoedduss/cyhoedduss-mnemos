from cyhoedduss.app import NexusApplication
from cyhoedduss.commands import CommandProcessor
from cyhoedduss.config import ConfigManager
from cyhoedduss.core import CoreEngine
from cyhoedduss.models import ProviderResponse
from cyhoedduss.storage.database import SQLiteDatabase
from cyhoedduss.vault_session import VaultSessionManager
from cyhoedduss_smart_memory.engine import SmartMemory


class EchoAdapter:
    def __init__(self, provider_id):
        self.provider_id = provider_id
        self.requires_credentials = False

    async def send(self, request):
        return ProviderResponse(
            provider=self.provider_id,
            model=request.model,
            content=f"{self.provider_id}: {request.message}",
        )


def make_full_app(tmp_path):
    phrase = "correct horse battery staple"
    vault = VaultSessionManager(tmp_path / "vault.json")
    vault.initialize(phrase, phrase)

    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(EchoAdapter("echo_a"))
    engine.register_provider(EchoAdapter("echo_b"))

    output = []
    database = SQLiteDatabase(tmp_path / "private" / "nexus.db")
    sm = SmartMemory(tmp_path / "smart_memory.db", phrase)

    app = NexusApplication(
        input_fn=lambda prompt: "",
        secret_fn=lambda prompt: "",
        output=output.append,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        database=database,
        color=False,
    )
    app.smart_memory = sm
    app.handle_line("/provider select echo_a")
    app.handle_line("/model select model-a")
    app.handle_line("/provider memory on")
    return app, vault, sm, output


def test_command_parser_new_project_history_rename():
    cp = CommandProcessor()
    assert cp.parse("/new").name == "new"
    assert cp.parse("/project").args == ("status",)
    assert cp.parse("/project create MNEMOS | Asisten").args == ("create", "MNEMOS | Asisten")
    assert cp.parse("/history rename 1 Judul Baru").args == ("rename", "1", "Judul Baru")
    assert cp.parse("/history delete 1 2").args == ("delete", "1,2")


def test_cross_provider_numbered_history_and_cleanup(tmp_path):
    app, vault, sm, output = make_full_app(tmp_path)
    try:
        app.handle_line("/project create MNEMOS | Asisten lokal")
        app.handle_line("/project decide Gunakan SQLite terenkripsi")
        app.handle_line("Saya lebih suka balasan ringkas.")

        first_session = app._active_conversation_id
        assert first_session is not None
        assert sm.get_history_thread(first_session) is not None
        assert len(sm.pending_candidates()) == 1

        # Setujui kandidat pakai nomor urut
        app.handle_line("/ingat daftar")
        app.handle_line("/ingat setujui 1")
        assert len(sm.all_memories()) == 1

        # Lanjutkan sesi yang sama dengan provider berbeda
        app.handle_line("/provider select echo_b")
        app.handle_line("/model select model-b")
        app.handle_line("/provider memory on")
        app.handle_line("/history list")
        app.handle_line("/history continue 1")
        app.handle_line("Lanjut pakai provider kedua")
        assert app._active_conversation_id == first_session

        # Sesi baru tetap membawa memori permanen & keputusan proyek sejak pesan pertama
        app.handle_line("/new")
        assert app._active_conversation_id is None
        ctx = app._build_memory_context(None, "balasan")
        assert ctx is not None
        assert "balasan ringkas" in ctx
        assert "Gunakan SQLite terenkripsi" in ctx

        # History list pakai nomor urut + rename + delete membersihkan thread Smart Memory
        output.clear()
        app.handle_line("/history list")
        assert any("[1]" in line for line in output)
        app.handle_line("/history rename 1 Sesi Utama")
        assert app.session_manager.get(first_session)["title"] == "Sesi Utama"

        app.handle_line("/history delete 1")
        assert app.session_manager.get(first_session) is None
        assert sm.get_history_thread(first_session) is None
        assert len(sm.all_memories()) == 1
    finally:
        sm.close()
        vault.close()
