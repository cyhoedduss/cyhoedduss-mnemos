import httpx
import pytest

from cyhoedduss.app import NexusApplication
from cyhoedduss.config import ConfigManager
from cyhoedduss.core import CoreEngine
from cyhoedduss.errors import ValidationError
from cyhoedduss.vault_session import VaultSessionManager
from cyhoedduss.history.encryption import HistoryCipher
from cyhoedduss.storage.database import SQLiteDatabase
from cyhoedduss.providers.gemini import GeminiProviderAdapter


class FakeVault:
    def __init__(self):
        self.state = type("State", (), {"value": "LOCKED"})()
        self.is_unlocked = False
        self.path = __import__("pathlib").Path("/nonexistent/test-vault")
        self.closed = False

    def close(self):
        self.closed = True

    def lock(self):
        self.state.value = "LOCKED"

    def list_providers(self):
        return []

    def get(self, provider):
        return None


def make_app(tmp_path, *, lines=(), secrets=(), engine=None):
    output = []
    line_iter = iter(lines)
    secret_iter = iter(secrets)
    app = NexusApplication(
        input_fn=lambda prompt: next(line_iter),
        secret_fn=lambda prompt: next(secret_iter),
        output=output.append,
        engine=engine or CoreEngine(vault_session_manager=FakeVault()),
        config=ConfigManager(tmp_path / "config.json"),
        vault=FakeVault(),
        color=False,
    )
    return app, output


def test_header_uses_nexus_identity_and_hint(tmp_path):
    app, output = make_app(tmp_path)
    app.render_header()
    rendered = "\n".join(output)
    assert "CYHOEDDUSS NEXUS" in rendered
    assert "Intelligent & Secure AI Provider Gateway" in rendered
    assert "Gunakan /help" in rendered


def test_help_advertises_history_but_not_memory_or_persona(tmp_path):
    app, output = make_app(tmp_path)
    app.handle_line("/help")
    rendered = "\n".join(output).lower()
    assert "/memory" not in rendered
    assert "/persona" not in rendered
    assert "/history list" in rendered
    assert "/history continue" in rendered
    assert "/provider select" in rendered


def test_model_list_shows_only_verified_models_without_unlocking_vault(tmp_path):
    app, output = make_app(tmp_path)
    app.handle_line("/provider select gemini")
    app.handle_line("/model list")

    rendered = "\\n".join(output)
    for model in (
        "gemini-3.1-flash-lite",
        "gemini-3-flash-preview",
        "gemini-3.5-flash-lite",
    ):
        assert model in rendered
    assert "gemini-2.5-flash" not in rendered
    assert "terverifikasi" in rendered.lower()
    assert app.vault.is_unlocked is False


def test_gemini_model_selection_accepts_verified_models_only(tmp_path):
    app, _ = make_app(tmp_path)
    app.handle_line("/provider select gemini")

    for model in app.VERIFIED_GEMINI_MODELS:
        app.handle_line(f"/model select {model}")
        assert app.selected_model == model

    with pytest.raises(ValidationError, match="belum diverifikasi"):
        app.handle_line("/model select gemini-model-not-tested")


def test_gemini_chat_rejects_unverified_legacy_configured_model(tmp_path):
    config = ConfigManager(tmp_path / "config.json")
    config.load()
    config.update(default_provider="gemini", default_model="gemini-old-model")
    app = NexusApplication(
        input_fn=lambda prompt: "",
        secret_fn=lambda prompt: "",
        output=lambda value: None,
        engine=CoreEngine(vault_session_manager=FakeVault()),
        config=config,
        vault=FakeVault(),
        color=False,
    )

    with pytest.raises(ValidationError, match="belum diverifikasi"):
        app.handle_line("test message")


def test_provider_selection_is_explicit_and_persisted(tmp_path):
    app, output = make_app(tmp_path)
    app.handle_line("/provider select gemini")
    assert app.selected_provider == "gemini"
    assert app.config.get("default_provider") == "gemini"


def test_unknown_provider_is_rejected(tmp_path):
    app, _ = make_app(tmp_path)
    with pytest.raises(Exception):
        app.handle_line("/provider select unknown")


def test_chat_is_rejected_until_provider_selected(tmp_path):
    app, _ = make_app(tmp_path)
    with pytest.raises(ValidationError):
        app.handle_line("Hello")


def test_chat_is_rejected_until_model_selected(tmp_path):
    app, _ = make_app(tmp_path)
    app.handle_line("/provider select gemini")
    with pytest.raises(ValidationError):
        app.handle_line("Hello")


def test_status_reports_actual_selection_and_vault_state(tmp_path):
    app, output = make_app(tmp_path)
    app.handle_line("/status")
    rendered = "\n".join(output)
    assert "gemini" in rendered
    assert "Belum dipilih" in rendered
    assert "LOCKED" not in rendered


def test_memory_commands_are_not_exposed_by_testing_shell(tmp_path):
    app, _ = make_app(tmp_path)
    with pytest.raises(ValidationError):
        app.handle_line("/memory list")


def test_exit_stops_loop(tmp_path):
    app, _ = make_app(tmp_path)
    app.handle_line("/exit")
    assert app.running is False


def test_vault_status_uses_session_state(tmp_path):
    app, output = make_app(tmp_path)
    app.handle_line("/vault status")
    assert output[-1] == "Vault: LOCKED"


from cyhoedduss.models import ProviderResponse, TokenUsage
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


def test_chat_uses_selected_provider_and_model(tmp_path):
    vault = FakeVault()
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(EchoAdapter())
    output = []

    app = NexusApplication(
        input_fn=lambda prompt: "",
        secret_fn=lambda prompt: "",
        output=output.append,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        color=False,
    )

    app.handle_line("/provider select echo")
    app.handle_line("/model select echo-model")
    app.handle_line("test message")

    assert "echo: test message" in output
    assert any(line.startswith("Waktu respons: ") for line in output)


def test_chat_displays_provider_token_usage(tmp_path):
    class UsageAdapter(EchoAdapter):
        async def send(self, request):
            return ProviderResponse(
                provider=self.provider_id,
                model=request.model,
                content="Measured response",
                usage=TokenUsage(
                    prompt_tokens=12,
                    completion_tokens=8,
                    total_tokens=20,
                    thoughts_tokens=2,
                ),
            )

    vault = FakeVault()
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(UsageAdapter())
    output = []
    app = NexusApplication(
        input_fn=lambda prompt: "",
        secret_fn=lambda prompt: "",
        output=output.append,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        color=False,
    )
    app.handle_line("/provider select echo")
    app.handle_line("/model select echo-model")
    app.handle_line("measure tokens")

    assert "Measured response" in output
    assert any("input=12" in line for line in output)
    assert any("output=8" in line for line in output)
    assert not any("thoughts=2" in line for line in output)
    assert any("total=20" in line for line in output)


def test_chat_continues_without_history_when_vault_is_locked(tmp_path):
    vault = FakeVault()
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(EchoAdapter())
    database = SQLiteDatabase(tmp_path / "private" / "nexus.db")
    output = []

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
    app._active_conversation_id = "stale-session"
    app._active_conversation_provider = "echo"
    app.handle_line("/provider select echo")
    app.handle_line("/model select echo-model")
    app.handle_line("message while locked")

    assert "echo: message while locked" in output
    assert any("Vault terkunci" in line for line in output)
    assert app._active_conversation_id is None
    assert app._active_conversation_provider is None
    with database.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0] == 0


def test_chat_continues_without_history_when_migration_is_required(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        HistoryCipher, "prepare", lambda self: "migration_required"
    )
    vault = FakeVault()
    vault.is_unlocked = True
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(EchoAdapter())
    database = SQLiteDatabase(tmp_path / "private" / "nexus.db")
    database.initialize()
    output = []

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
    app._active_conversation_id = "stale-session"
    app._active_conversation_provider = "echo"
    app.handle_line("/provider select echo")
    app.handle_line("/model select echo-model")
    app.handle_line("message before migration")

    assert "echo: message before migration" in output
    assert any("Migrasi HISTORY diperlukan" in line for line in output)
    assert app._active_conversation_id is None
    assert app._active_conversation_provider is None
    with database.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0] == 0


def test_vault_init_add_list_and_remove_with_real_session(tmp_path):
    phrase = "correct horse battery staple"
    secret_values = iter([
        phrase,
        phrase,
        phrase,
        "test-api-key-value",
        phrase,
    ])
    vault = VaultSessionManager(tmp_path / "vault.json")
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(EchoAdapter())
    output = []

    app = NexusApplication(
        input_fn=lambda prompt: "",
        secret_fn=lambda prompt: next(secret_values),
        output=output.append,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        color=False,
    )

    try:
        app.handle_line("/vault init")
        assert vault.is_unlocked

        app.handle_line("/vault add echo")
        assert vault.get("echo") == "test-api-key-value"

        app.handle_line("/vault list")
        assert "echo" in output[-1]

        # Credential contents must never be printed.
        assert "test-api-key-value" not in "\n".join(output)

        app.handle_line("/vault remove echo")
        assert vault.get("echo") is None
    finally:
        vault.close()


def test_vault_add_rejects_unregistered_provider_before_secret_prompt(
    tmp_path,
):
    vault = FakeVault()
    engine = CoreEngine(vault_session_manager=vault)
    secret_prompts = []

    def secret_fn(prompt):
        secret_prompts.append(prompt)
        return "unused"

    app = NexusApplication(
        input_fn=lambda prompt: "",
        secret_fn=secret_fn,
        output=lambda value: None,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        color=False,
    )

    with pytest.raises(Exception):
        app.handle_line("/vault add unknown")

    assert secret_prompts == []


def test_vault_remove_rejects_unregistered_provider_before_secret_prompt(
    tmp_path,
):
    vault = FakeVault()
    engine = CoreEngine(vault_session_manager=vault)
    secret_prompts = []

    def secret_fn(prompt):
        secret_prompts.append(prompt)
        return "unused"

    app = NexusApplication(
        input_fn=lambda prompt: "",
        secret_fn=secret_fn,
        output=lambda value: None,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        color=False,
    )

    with pytest.raises(Exception):
        app.handle_line("/vault remove unknown")

    assert secret_prompts == []


def test_main_menu_contains_numbered_options(tmp_path):
    app, output = make_app(tmp_path)
    app._show_main_menu()
    rendered = "\\n".join(output)
    for item in (
        "1. Mulai percakapan",
        "2. Vault",
        "3. Provider",
        "4. Status sistem",
        "5. Bantuan",
        "0. Keluar",
    ):
        assert item in rendered


def test_header_shows_offline_indicator_by_default(tmp_path):
    app, output = make_app(tmp_path)
    app.render_header()
    assert any("OFFLINE" in line for line in output)


def test_successful_response_records_provider_and_model(tmp_path):
    vault = FakeVault()
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(EchoAdapter())
    app = NexusApplication(
        input_fn=lambda prompt: "",
        secret_fn=lambda prompt: "",
        output=lambda value: None,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        color=False,
    )
    app.handle_line("/provider select echo")
    app.handle_line("/model select echo-model")
    app.handle_line("hello")
    assert app.connection_status == "ONLINE"
    assert app.connected_provider == "echo"
    assert app.connected_model == "echo-model"


def test_run_uses_numbered_menu_and_closes_vault(tmp_path):
    app, output = make_app(tmp_path, lines=("0",))
    app.run()
    assert app.running is False
    assert app.vault.closed is True
    assert any("1. Mulai percakapan" in line for line in output)


def test_gemini_menu_model_selection_uses_verified_model_list(tmp_path):
    app, _ = make_app(tmp_path, lines=("1",))
    app.handle_line("/provider select gemini")
    app._menu_model()
    assert app.selected_model == app.VERIFIED_GEMINI_MODELS[0]


@pytest.mark.parametrize("choice, expected", [
    ("1", "openai/gpt-oss-20b"),
    ("2", "openai/gpt-oss-120b"),
    ("3", "qwen/qwen3.8-27b"),
])
def test_groq_menu_model_selection_uses_verified_model_list(
    tmp_path, choice, expected
):
    app, output = make_app(tmp_path, lines=(choice,))
    app._select_provider("groq")
    app._menu_model()
    rendered = "\\n".join(output)
    assert app.selected_model == expected
    assert "Model Groq terverifikasi" in rendered
    for model in app.VERIFIED_GROQ_MODELS:
        assert model in rendered

def test_default_registration_excludes_deferred_openrouter(tmp_path):
    app, _ = make_app(tmp_path)
    providers = app.engine.list_providers()

    assert "gemini" in providers
    assert "groq" in providers
    assert "openrouter" not in providers
    assert app.engine.permission_manager.is_allowed("gemini", "persona")
    assert app.engine.permission_manager.is_allowed("groq", "persona")




def test_provider_switch_clears_previous_provider_model(tmp_path):
    app, _ = make_app(tmp_path)
    app._select_provider("gemini")
    app._select_model(app.VERIFIED_GEMINI_MODELS[0])

    app._select_provider("groq")

    assert app.selected_model is None
    assert app.config.get("default_model") is None

    app._select_model(app.VERIFIED_GROQ_MODELS[0])
    app._select_provider("gemini")

    assert app.selected_model is None
    assert app.config.get("default_model") is None


def test_groq_model_selection_rejects_unverified_model(tmp_path):
    app, _ = make_app(tmp_path)
    app._select_provider("groq")

    with pytest.raises(ValidationError, match="belum diverifikasi"):
        app._select_model("groq-model-not-tested")


def test_groq_chat_rejects_unverified_legacy_model(tmp_path):
    app, _ = make_app(tmp_path)
    app._select_provider("groq")
    app.selected_model = "groq-old-model"

    with pytest.raises(ValidationError, match="belum diverifikasi"):
        app.handle_line("pesan uji")


def test_help_menu_executes_commands_and_returns_to_main_menu(tmp_path):
    app, output = make_app(
        tmp_path,
        lines=("5", "/status", "/back", "0"),
    )
    app.run()
    rendered = "\n".join(output)

    assert "Perintah NEXUS Testing:" in rendered
    assert "Status NEXUS:" in rendered
    assert "Provider terdaftar" in rendered
    assert app.running is False
    assert app.vault.closed is True


def test_help_menu_executes_history_list_command(tmp_path):
    app, output = make_app(
        tmp_path,
        lines=("5", "/history list", "/back", "0"),
    )

    app.run()
    rendered = "\n".join(output)

    assert "History belum tersedia" in rendered


def test_help_menu_exit_command_stops_application(tmp_path):
    app, output = make_app(tmp_path, lines=("/exit",))

    app._help_menu()

    assert app.running is False


def test_vault_menu_stays_open_until_back_selection(tmp_path):
    app, output = make_app(
        tmp_path,
        lines=("2", "1", "7", "0", "0"),
    )
    app.vault.is_unlocked = True
    app.vault.state.value = "UNLOCKED"

    app.run()
    rendered = "\\n".join(output)

    assert "Vault: UNLOCKED" in rendered
    assert "Provider berkredensial: Kosong" in rendered
    assert app.running is False
    assert app.vault.closed is True
