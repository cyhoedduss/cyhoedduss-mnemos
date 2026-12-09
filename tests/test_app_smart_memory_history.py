from cyhoedduss.app import NexusApplication
from cyhoedduss.config import ConfigManager
from cyhoedduss.core import CoreEngine
from cyhoedduss.models import ProviderResponse
from cyhoedduss.storage.database import SQLiteDatabase
from cyhoedduss.vault_session import VaultSessionManager


class EchoAdapter:
    provider_id = "echo"
    requires_credentials = False

    async def send(self, request):
        return ProviderResponse(
            provider=self.provider_id,
            model=request.model,
            content=f"echo: {request.message}",
        )


class RecordingSmartMemory:
    def __init__(self):
        self.link = None
        self.summary_update = None

    def get_or_create_history_thread(self, history_session_id, title):
        self.link = (history_session_id, title)
        return "thread-test"

    def update_summary_from_history(
        self, thread_id, messages, keep_recent=8
    ):
        self.summary_update = (thread_id, messages, keep_recent)


class FailingSmartMemory:
    def get_or_create_history_thread(self, history_session_id, title):
        raise RuntimeError("simulated Smart Memory failure")


def make_history_app(tmp_path):
    phrase = "correct horse battery staple"
    vault = VaultSessionManager(tmp_path / "vault.json")
    vault.initialize(phrase, phrase)

    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(EchoAdapter())

    output = []
    database = SQLiteDatabase(tmp_path / "private" / "nexus.db")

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

    app.handle_line("/provider select echo")
    app.handle_line("/model select echo-model")
    return app, vault, output


def test_history_success_updates_smart_memory_summary(tmp_path):
    app, vault, output = make_history_app(tmp_path)
    memory = RecordingSmartMemory()
    app.smart_memory = memory

    try:
        app.handle_line("pesan integrasi pertama")

        session_id = app._active_conversation_id
        assert session_id
        assert app._active_conversation_provider == "echo"

        assert memory.link is not None
        assert memory.link[0] == session_id

        thread_id, messages, keep_recent = memory.summary_update
        assert thread_id == "thread-test"
        assert keep_recent == 8
        assert [(item["role"], item["content"]) for item in messages] == [
            ("user", "pesan integrasi pertama"),
            ("assistant", "echo: pesan integrasi pertama"),
        ]

        assert not any("Ringkasan Smart Memory gagal" in line for line in output)
    finally:
        vault.close()


def test_smart_memory_failure_does_not_rollback_history(tmp_path):
    app, vault, output = make_history_app(tmp_path)
    app.smart_memory = FailingSmartMemory()

    try:
        app.handle_line("pesan tetap tersimpan")

        session_id = app._active_conversation_id
        assert session_id
        assert app._active_conversation_provider == "echo"

        messages = app.history_manager.get_messages(session_id)
        assert [(item["role"], item["content"]) for item in messages] == [
            ("user", "pesan tetap tersimpan"),
            ("assistant", "echo: pesan tetap tersimpan"),
        ]

        assert any(
            "Ringkasan Smart Memory gagal diperbarui" in line
            and "HISTORY tetap tersimpan" in line
            for line in output
        )
    finally:
        vault.close()
