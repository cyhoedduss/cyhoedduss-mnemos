import pytest
from cyhoedduss.app import NexusApplication
from cyhoedduss.config import ConfigManager
from cyhoedduss.core import CoreEngine
from cyhoedduss.errors import ValidationError
from cyhoedduss.models import ProviderResponse
from cyhoedduss.persona.manager import PersonaManager, SYSTEM_PERSONA_ID
from cyhoedduss.providers.permissions import ProviderPermissionManager
from cyhoedduss.storage.database import SQLiteDatabase
from cyhoedduss.vault_session import VaultSessionManager


class CaptureAdapter:
    requires_credentials = False

    def __init__(self, provider_id):
        self.provider_id = provider_id
        self.requests = []

    async def send(self, request):
        self.requests.append(request)
        return ProviderResponse(
            provider=self.provider_id,
            model=request.model,
            content=f"reply-{self.provider_id}-{len(self.requests)}",
        )


def build_integration_app(tmp_path):
    database = SQLiteDatabase(tmp_path / "nexus.db")

    # HISTORY memerlukan Vault yang sudah terbuka.
    # Gunakan Vault sementara khusus untuk setiap tes.
    vault = VaultSessionManager(tmp_path / "vault.json")
    test_passphrase = "integration-test-passphrase"
    vault.initialize(test_passphrase, test_passphrase)

    persona_manager = PersonaManager(database=database)
    permissions = ProviderPermissionManager()
    engine = CoreEngine(
        persona_manager=persona_manager,
        permission_manager=permissions,
    )

    echo = CaptureAdapter("echo")
    alternate = CaptureAdapter("alternate")
    engine.register_provider(echo)
    engine.register_provider(alternate)

    app = NexusApplication(
        input_fn=lambda prompt: "",
        secret_fn=lambda prompt: "",
        output=lambda value: None,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        color=False,
        database=database,
        vault=vault,
    )
    return app, database, persona_manager, permissions, echo, alternate


def test_history_resume_restores_context_and_same_session(tmp_path):
    app, database, _, _, echo, _ = build_integration_app(tmp_path)

    app._select_provider("echo")
    app._select_model("echo-model")
    app.handle_line("pesan pertama")

    session_id = app._active_conversation_id
    assert session_id is not None

    # Simulasikan aplikasi yang kehilangan sesi aktif, lalu melanjutkan
    # kembali sesi yang sama melalui perintah History.
    app._active_conversation_id = None
    app._active_conversation_provider = None
    app._history_command("continue", session_id)

    assert app._active_conversation_id == session_id
    assert app.selected_model == "echo-model"

    app.handle_line("pesan lanjutan")

    assert len(echo.requests) == 2
    resumed_request = echo.requests[1]

    assert resumed_request.conversation_id == session_id
    assert "pesan pertama" in resumed_request.message
    assert "reply-echo-1" in resumed_request.message
    assert "pesan lanjutan" in resumed_request.message

    with database.connection() as db:
        rows = db.execute(
            "SELECT role, content FROM messages "
            "WHERE conversation_id = ? ORDER BY rowid",
            (session_id,),
        ).fetchall()

    assert [row[0] for row in rows] == [
        "user", "assistant", "user", "assistant"
    ]

    # Database harus menyimpan ciphertext, bukan plaintext.
    assert all(row[1].startswith("fernet:v1:") for row in rows)
    assert "pesan pertama" not in [row[1] for row in rows]
    assert "pesan lanjutan" not in [row[1] for row in rows]

    # API HISTORY harus mengembalikan isi yang sudah didekripsi.
    decrypted = app.history_manager.get_messages(session_id)
    assert [item["content"] for item in decrypted] == [
        "pesan pertama",
        "reply-echo-1",
        "pesan lanjutan",
        "reply-echo-2",
    ]


def test_persona_permission_is_checked_again_after_provider_switch(tmp_path):
    app, database, persona_manager, permissions, echo, alternate = (
        build_integration_app(tmp_path)
    )

    active_persona = persona_manager.active()
    assert active_persona.id == SYSTEM_PERSONA_ID

    permissions.set_permission("echo", "persona", True)

    app._select_provider("echo")
    app._select_model("echo-model")
    app.handle_line("pesan untuk echo")

    assert len(echo.requests) == 1
    assert echo.requests[0].persona_instruction
    assert "CYHOEDDUSS" in echo.requests[0].persona_instruction

    first_session_id = app._active_conversation_id
    assert first_session_id is not None

    # Provider berbeda harus memulai sesi berbeda dan tidak mewarisi izin.
    app._select_provider("alternate")
    app._select_model("alternate-model")
    app.handle_line("pesan untuk alternate")

    assert len(alternate.requests) == 1
    assert alternate.requests[0].persona_instruction is None

    second_session_id = app._active_conversation_id
    assert second_session_id is not None
    assert second_session_id != first_session_id

    # Persona global tetap sama meskipun provider berubah.
    assert persona_manager.active().id == SYSTEM_PERSONA_ID

    with database.connection() as db:
        sessions = db.execute(
            "SELECT id, provider FROM conversations ORDER BY created_at, rowid"
        ).fetchall()

    assert (first_session_id, "echo") in sessions
    assert (second_session_id, "alternate") in sessions


def test_history_resume_reapplies_system_persona(tmp_path):
    app, _, persona_manager, permissions, echo, _ = (
        build_integration_app(tmp_path)
    )

    permissions.set_permission("echo", "persona", True)
    app._select_provider("echo")
    app._select_model("echo-model")

    app.handle_line("pesan pertama")
    session_id = app._active_conversation_id

    assert session_id is not None
    assert echo.requests[0].persona_instruction
    assert "CYHOEDDUSS" in echo.requests[0].persona_instruction

    # Simulasikan sesi aktif hilang sebelum History dilanjutkan.
    app._active_conversation_id = None
    app._active_conversation_provider = None
    app._history_command("continue", session_id)

    assert app._active_conversation_id == session_id
    assert persona_manager.active().id == SYSTEM_PERSONA_ID

    app.handle_line("pesan setelah melanjutkan History")

    assert len(echo.requests) == 2
    resumed_request = echo.requests[1]

    assert resumed_request.conversation_id == session_id
    assert resumed_request.persona_instruction
    assert "CYHOEDDUSS" in resumed_request.persona_instruction
    assert persona_manager.active().id == SYSTEM_PERSONA_ID




def test_chat_keeps_provider_response_when_history_storage_fails(tmp_path):
    app, database, _, _, _, _ = build_integration_app(tmp_path)
    output = []
    app.output = output.append
    app._select_provider("echo")
    app._select_model("echo-model")

    def fail_to_save(*args, **kwargs):
        raise RuntimeError("simulated storage failure")

    app.history_manager.add_exchange = fail_to_save
    app.handle_line("pesan yang tidak dapat disimpan")

    assert "reply-echo-1" in output
    assert any("gagal disimpan ke History" in item for item in output)
    assert app.connection_status == "ONLINE"
    assert app.connected_provider == "echo"
    assert app._active_conversation_id is None
    assert app._active_conversation_provider is None
    assert app.session_manager.list_sessions() == []


def test_history_resume_rejects_unverified_groq_model(tmp_path):
    app, _, _, _, _, _ = build_integration_app(tmp_path)
    session = app.session_manager.create("groq", "legacy groq session")
    app.history_manager.add_exchange(
        session["id"],
        "pesan lama",
        "jawaban lama",
        "groq",
        "groq-model-no-longer-verified",
    )

    app._select_provider("groq")

    with pytest.raises(ValidationError, match="tidak lagi terverifikasi"):
        app._history_command("continue", session["id"])
