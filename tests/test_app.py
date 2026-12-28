import httpx
import pytest
from types import SimpleNamespace

from cyhoedduss.app import NexusApplication
from cyhoedduss.config import ConfigManager
from cyhoedduss.core import CoreEngine
from cyhoedduss.persona.manager import PersonaManager
from cyhoedduss.errors import ProviderError, ProviderHTTPError, ValidationError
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
    assert "CYHOEDDUSS-MNEMOS" in rendered
    assert "Intelligent & Secure AI Provider Gateway" in rendered
    assert app._app_version_label() in rendered


def test_help_advertises_history_and_persona_but_not_memory(tmp_path):
    app, output = make_app(tmp_path)
    app.handle_line("/help")
    rendered = "\n".join(output).lower()
    assert "/memory" not in rendered
    assert "/persona address" in rendered
    assert "/history list" in rendered
    assert "/history continue" in rendered
    assert "/provider select" in rendered
    assert "/copy" in rendered


def test_model_list_shows_only_verified_models_without_unlocking_vault(tmp_path):
    app, output = make_app(tmp_path)
    app._use_discovery_cache = False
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
    app._select_provider("gemini")
    app.selected_model = "gemini-old-model"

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


def test_powerbrain_is_default_provider_and_model_on_startup(tmp_path):
    app, _ = make_app(tmp_path)

    assert app.selected_provider == "powerbrain"
    assert app.selected_model == "gpt-5"
    assert "powerbrain" in app.engine.list_providers()

def test_chat_is_rejected_until_model_selected(tmp_path):
    app, _ = make_app(tmp_path)
    app.handle_line("/provider select gemini")
    with pytest.raises(ValidationError):
        app.handle_line("Hello")


def test_status_reports_powerbrain_default_and_vault_state(tmp_path):
    app, output = make_app(tmp_path)
    app.handle_line("/status")
    rendered = "\n".join(output).lower()

    assert "powerbrain" in rendered
    assert "gpt-5" in rendered
    assert "belum dipilih" not in rendered
    assert "vault              : locked" in rendered
    assert "smart memory       : inactive" in rendered
    assert "izin smart memory  : off" in rendered

def test_memory_commands_are_not_exposed_by_testing_shell(tmp_path):
    app, _ = make_app(tmp_path)
    with pytest.raises(ValidationError):
        app.handle_line("/memory list")


def test_exit_stops_loop(tmp_path):
    app, _ = make_app(tmp_path)
    app.handle_line("/exit")
    assert app.running is False



def test_vault_menu_pauses_after_action_result(tmp_path):
    app, output = make_app(tmp_path, lines=("1", "", "0"))

    app._menu_vault()

    assert "Vault: LOCKED" in output
    assert "Pengelolaan Credential Vault" in output
    assert app.running is True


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
        assert "echo" in "\n".join(output[-3:])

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
        "[Percakapan & Sesi]",
        " 1. Mulai percakapan",
        " 2. Riwayat & Sesi (History)",
        " 3. Antarmuka Percakapan",
        "[Model, Memori & Alat]",
        " 4. Provider",
        " 5. Smart Memory",
        " 6. Agent & Web Search",
        " 7. Storage",
        " 8. Project & Persona",
        " 9. Skill & Schedule",
        "[Keamanan & Sistem]",
        "10. Vault & API Key",
        "11. Status Sistem",
        "12. Bantuan",
        " 0. Keluar",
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


def test_main_menu_history_list_pauses_before_redrawing(tmp_path):
    app, output = make_app(
        tmp_path,
        lines=("/history list", "", "0"),
    )
    prompts = []
    original_input = app.input_fn

    def tracked_input(prompt):
        prompts.append(prompt)
        return original_input(prompt)

    app.input_fn = tracked_input
    app.handle_line = lambda line: output.append("HASIL HISTORY")

    app.run()

    assert "Tekan Enter untuk kembali ke menu..." in prompts
    assert "HASIL HISTORY" in output
    assert app.vault.closed is True


def test_main_menu_persona_address_pauses_before_redrawing(tmp_path):
    app, output = make_app(
        tmp_path,
        lines=("/persona address", "", "0"),
    )
    prompts = []
    original_input = app.input_fn

    def tracked_input(prompt):
        prompts.append(prompt)
        return original_input(prompt)

    app.input_fn = tracked_input
    app.handle_line = lambda line: output.append("HASIL PERSONA")

    app.run()

    assert "Tekan Enter untuk kembali ke menu..." in prompts
    assert "HASIL PERSONA" in output
    assert app.vault.closed is True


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
    assert "Pilih model Groq:" in rendered
    for model in app.VERIFIED_GROQ_MODELS:
        assert model in rendered

def test_default_registration_includes_powerbrain_and_persona_permission(
    tmp_path,
):
    app, _ = make_app(tmp_path)
    providers = app.engine.list_providers()
    permissions = app.engine.permission_manager

    assert "gemini" in providers
    assert "groq" in providers
    assert "openrouter" in providers
    assert "powerbrain" in providers
    assert permissions.is_allowed("powerbrain", "persona")
    assert permissions.is_allowed("gemini", "persona")
    assert permissions.is_allowed("groq", "persona")
    assert permissions.is_allowed("openrouter", "persona")

def test_deepseek_web_registration_keeps_persona_denied(tmp_path):
    app, _ = make_app(tmp_path)

    assert "deepseek_web" in app.engine.list_providers()
    assert app.selected_provider == "powerbrain"
    assert app.selected_model == "gpt-5"
    assert not app.engine.permission_manager.is_allowed(
        "deepseek_web", "persona"
    )


def test_deepseek_web_provider_selection_uses_fixed_model(tmp_path):
    app, _ = make_app(tmp_path)

    app.handle_line("/provider select deepseek_web")

    assert app.selected_provider == "deepseek_web"
    assert app.selected_model == "deepseek-web"
    assert app.config.get("default_provider") == "deepseek_web"
    assert app.config.get("default_model") == "deepseek-web"


def test_deepseek_web_vault_add_list_and_remove_with_real_session(
    tmp_path,
):
    phrase = "correct horse battery staple"
    fake_token = "fake-deepseek-web-token-for-ui-test"
    secret_values = iter([
        phrase,
        phrase,
        phrase,
        fake_token,
        phrase,
    ])

    vault = VaultSessionManager(tmp_path / "vault.json")
    engine = CoreEngine(vault_session_manager=vault)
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
        app.handle_line("/vault add deepseek_web")

        assert vault.get_deepseek_web_token() == fake_token

        app.handle_line("/vault list")
        rendered = "\\n".join(output)
        assert "deepseek_web" in rendered
        assert fake_token not in rendered

        app.handle_line("/vault remove deepseek_web")
        assert vault.get_deepseek_web_token() is None
        assert fake_token not in "\\n".join(output)
    finally:
        vault.close()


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
    app_probe, _ = make_app(tmp_path)
    show_all_idx = str(len(app_probe._help_groups()) + 1)
    status_idx = str(next(i for i, (cmd, _) in enumerate(app_probe._help_entries(), 1) if cmd == "/status"))
    app, output = make_app(
        tmp_path,
        lines=("12", show_all_idx, status_idx, "", "/back", "/back", "0"),
    )
    app.run()
    rendered = "\n".join(output)

    assert "Bantuan CYHOEDDUSS-MNEMOS" in rendered
    assert "Daftar Perintah CYHOEDDUSS-MNEMOS:" in rendered
    assert "Status MNEMOS:" in rendered
    assert "Provider terdaftar" in rendered
    assert app.running is False
    assert app.vault.closed is True


def test_help_menu_executes_history_list_command(tmp_path):
    app_probe, _ = make_app(tmp_path)
    show_all_idx = str(len(app_probe._help_groups()) + 1)
    hist_idx = str(next(i for i, (cmd, _) in enumerate(app_probe._help_entries(), 1) if cmd == "/history list"))
    app, output = make_app(
        tmp_path,
        lines=("12", show_all_idx, hist_idx, "", "/back", "/back", "0"),
    )

    app.run()
    rendered = "\n".join(output)

    assert "History belum tersedia" in rendered


def test_help_menu_exit_command_stops_application(tmp_path):
    app_probe, _ = make_app(tmp_path)
    show_all_idx = str(len(app_probe._help_groups()) + 1)
    exit_idx = str(next(i for i, (cmd, _) in enumerate(app_probe._help_entries(), 1) if cmd == "/exit"))
    app, _ = make_app(tmp_path, lines=(show_all_idx, exit_idx))

    app._help_menu()

    assert app.running is False


def test_vault_menu_stays_open_until_back_selection(tmp_path):
    app, output = make_app(
        tmp_path,
        lines=("10", "1", "", "7", "", "0", "0"),
    )
    app.vault.is_unlocked = True
    app.vault.state.value = "UNLOCKED"

    app.run()
    rendered = "\\n".join(output)

    assert "Vault: UNLOCKED" in rendered
    assert "Kredensial Tersimpan" in rendered
    assert "Kosong" in rendered
    assert app.running is False
    assert app.vault.closed is True


def test_aihorde_model_refresh_filters_catalog_and_records_metadata(
    tmp_path, monkeypatch
):
    app, output = make_app(tmp_path)
    app.handle_line("/provider select aihorde")
    adapter = app.engine.provider_registry.get("aihorde")
    allowed = app.VERIFIED_AIHORDE_MODELS[0]

    async def fake_list_models(credential=None):
        return [
            {
                "id": allowed,
                "workers": 4,
                "context_length": 8192,
                "top_provider": {"max_completion_tokens": 2048},
            },
            {"id": "unlisted/private-model", "workers": 99},
        ]

    async def fake_list_model_status():
        return [{"name": allowed, "count": 4}]

    monkeypatch.setattr(adapter, "list_models", fake_list_models)
    monkeypatch.setattr(
        adapter.transport, "list_model_status", fake_list_model_status
    )
    app.handle_line("/model refresh")

    assert app.aihorde_refresh_status == "Berhasil"
    assert app.aihorde_refresh_success_at is not None
    assert app.aihorde_model_metadata == {
        allowed: {
            "workers": 4,
            "context_length": 8192,
            "max_completion_tokens": 2048,
        }
    }
    assert any("berhasil" in line.lower() for line in output)


def test_aihorde_failed_refresh_preserves_previous_snapshot(
    tmp_path, monkeypatch
):
    app, output = make_app(tmp_path)
    app.handle_line("/provider select aihorde")
    adapter = app.engine.provider_registry.get("aihorde")

    previous = {app.VERIFIED_AIHORDE_MODELS[0]: {"workers": 3}}
    app.aihorde_model_metadata = previous.copy()

    async def failed_list_models(credential=None):
        raise RuntimeError("simulated network failure")

    monkeypatch.setattr(adapter, "list_models", failed_list_models)
    app.handle_line("/model refresh")

    assert app.aihorde_refresh_status == "Gagal"
    assert app.aihorde_model_metadata == previous
    assert app.aihorde_refresh_attempted_at is not None
    assert any("gagal" in line.lower() for line in output)


def test_aihorde_api_key_refresh_rejects_locked_vault(
    tmp_path, monkeypatch
):
    app, output = make_app(tmp_path)
    app.handle_line("/provider select aihorde")
    adapter = app.engine.provider_registry.get("aihorde")
    adapter.auth_mode = "api_key"
    called = []

    async def should_not_be_called(credential=None):
        called.append(credential)
        return []

    monkeypatch.setattr(adapter, "list_models", should_not_be_called)
    app.handle_line("/model refresh")

    assert app.vault.is_unlocked is False
    assert called == []
    assert app.aihorde_refresh_status == "Gagal"
    assert any("gagal" in line.lower() for line in output)


def test_aihorde_model_list_always_shows_all_13_models(tmp_path):
    app, output = make_app(tmp_path)
    app.handle_line("/provider select aihorde")
    app.aihorde_model_metadata = {
        app.VERIFIED_AIHORDE_MODELS[0]: {"workers": 2},
        app.VERIFIED_AIHORDE_MODELS[1]: {"workers": 0},
    }

    app.handle_line("/model list")
    rendered = "\n".join(output)

    for model in app.VERIFIED_AIHORDE_MODELS:
        assert model in rendered

    assert "Available (2)" in rendered
    assert "No Worker (0)" in rendered
    assert "Unknown" in rendered
    assert len(app.VERIFIED_AIHORDE_MODELS) == 13
    assert app.vault.is_unlocked is False


def test_aihorde_refresh_does_not_expose_raw_exception(tmp_path, monkeypatch):
    app, output = make_app(tmp_path)
    app.handle_line("/provider select aihorde")
    adapter = app.engine.provider_registry.get("aihorde")

    async def failed_list_models(credential=None):
        raise RuntimeError("SECRET_TOKEN_DO_NOT_DISPLAY")

    monkeypatch.setattr(adapter, "list_models", failed_list_models)
    app.handle_line("/model refresh")

    rendered = "\n".join(output)
    assert "SECRET_TOKEN_DO_NOT_DISPLAY" not in rendered
    assert "Gangguan jaringan atau respons provider." in rendered
    assert app.aihorde_refresh_status == "Gagal"


def test_copy_without_previous_response_reports_no_answer(tmp_path):
    app, output = make_app(tmp_path)

    app.handle_line("/copy")

    assert output == ["Belum ada jawaban AI untuk disalin."]


def test_copy_sends_only_last_response_to_clipboard(tmp_path, monkeypatch):
    app, output = make_app(tmp_path)
    copied = {}

    def fake_run(args, **kwargs):
        copied["args"] = args
        copied["input"] = kwargs["input"]
        return type("Result", (), {"returncode": 0})()

    monkeypatch.setattr("cyhoedduss.app.subprocess.run", fake_run)
    app._last_response_content = "Paragraf satu.\\n\\nParagraf dua."

    app.handle_line("/copy")

    assert copied["args"] == ["termux-clipboard-set"]
    assert copied["input"] == "Paragraf satu.\\n\\nParagraf dua."
    assert output == ["Jawaban AI terakhir berhasil disalin."]


def test_copy_reports_missing_clipboard_command(tmp_path, monkeypatch):
    app, output = make_app(tmp_path)

    def missing_command(*args, **kwargs):
        raise FileNotFoundError()

    monkeypatch.setattr("cyhoedduss.app.subprocess.run", missing_command)
    app._last_response_content = "Jawaban uji"

    app.handle_line("/copy")

    assert len(output) == 1
    assert "termux-api" in output[0]


def test_zai_is_registered_with_persona_and_verified_catalog(tmp_path):
    app, _ = make_app(tmp_path)
    providers = app.engine.list_providers()

    assert "zai" in providers
    assert app.engine.permission_manager.is_allowed("zai", "persona")
    assert app.VERIFIED_ZAI_MODELS == (
        "glm-4.5-flash",
        "glm-4.7-flash",
    )


def test_zai_model_menu_hides_evaluation_status(tmp_path):
    app, output = make_app(tmp_path, lines=("1",))
    app._select_provider("zai")
    app._menu_model()

    rendered = "\\n".join(output)
    assert app.selected_model == "glm-4.5-flash"
    assert "Pilih model Z.ai:" in rendered
    assert "glm-4.5-flash" in rendered
    assert "glm-4.7-flash" in rendered
    assert "EVALUASI AWAL LULUS" not in rendered
    assert "MENUNGGU RETEST API" not in rendered


def test_zai_rejects_unregistered_model(tmp_path):
    app, _ = make_app(tmp_path)
    app._select_provider("zai")

    with pytest.raises(ValidationError, match="belum diverifikasi"):
        app._select_model("glm-model-not-registered")



@pytest.mark.parametrize(
    ("provider_id", "model"),
    [
        ("groq", "openai/gpt-oss-20b"),
        ("zai", "glm-4.5-flash"),
    ],
)
def test_groq_zai_availability_probe_uses_authenticated_chat(
    tmp_path, monkeypatch, provider_id, model
):
    app, _ = make_app(tmp_path)
    app.vault.is_unlocked = True
    monkeypatch.setattr(
        app.vault, "get", lambda requested_provider: "test-credential"
    )

    from types import SimpleNamespace

    adapter = app.engine.provider_registry.get(provider_id)
    captured = {}

    if provider_id == "zai":
        async def fake_send_authenticated(request, credential):
            captured["request"] = request
            captured["credential"] = credential
            return SimpleNamespace(
                provider="zai",
                model=request.model,
                content="OK",
            )

        monkeypatch.setattr(
            adapter, "send_authenticated", fake_send_authenticated
        )
    else:
        async def fake_create_chat_completion(
            payload, credential, *, timeout=None
        ):
            captured["payload"] = payload
            captured["credential"] = credential
            captured["timeout"] = timeout
            return {
                "id": "availability-probe",
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": "OK",
                    }
                }],
            }

        monkeypatch.setattr(
            adapter.transport,
            "create_chat_completion",
            fake_create_chat_completion,
        )

    available, diagnostic = app._probe_model_availability(provider_id, model)

    assert available is True
    assert diagnostic == "confirmed"
    assert captured["credential"] == "test-credential"

    if provider_id == "zai":
        assert captured["request"].model == model
        assert captured["request"].message == "Reply with OK."
    else:
        assert captured["payload"]["model"] == model
        assert captured["payload"]["max_tokens"] == 64
        assert captured["timeout"] is None


@pytest.mark.parametrize(
    ("provider_id", "model"),
    [
        ("groq", "openai/gpt-oss-20b"),
        ("zai", "glm-4.5-flash"),
    ],
)
def test_groq_zai_availability_probe_classifies_model_rejection(
    tmp_path, monkeypatch, provider_id, model
):
    app, _ = make_app(tmp_path)
    app.vault.is_unlocked = True
    monkeypatch.setattr(
        app.vault, "get", lambda requested_provider: "test-credential"
    )

    adapter = app.engine.provider_registry.get(provider_id)

    if provider_id == "zai":
        async def reject_model(request, credential):
            raise ProviderError("Z.ai chat request failed.")

        monkeypatch.setattr(
            adapter, "send_authenticated", reject_model
        )
        expected_diagnostic = "provider_error"
    else:
        async def reject_model(payload, credential, *, timeout=None):
            raise ProviderHTTPError("Model rejected", 404)

        monkeypatch.setattr(
            adapter.transport,
            "create_chat_completion",
            reject_model,
        )
        expected_diagnostic = "provider_rejected"

    available, diagnostic = app._probe_model_availability(provider_id, model)

    assert available is False
    assert diagnostic == expected_diagnostic


def test_vault_add_remove_cloudflare_without_provider_registration(
    tmp_path,
):
    phrase = "correct horse battery staple"
    account_id = "d" * 32
    api_token = "fake-cloudflare-app-token"
    secret_values = iter([
        phrase,
        account_id,
        api_token,
        phrase,
    ])

    vault = VaultSessionManager(tmp_path / "vault.json")
    vault.initialize(phrase, phrase)
    engine = CoreEngine(vault_session_manager=vault)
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

    app.handle_line("/vault add cloudflare")
    assert vault.get_cloudflare_credentials() == {
        "account_id": account_id,
        "api_token": api_token,
    }

    rendered = "\n".join(output)
    assert account_id not in rendered
    assert api_token not in rendered

    app.handle_line("/vault remove cloudflare")
    assert vault.get_cloudflare_credentials() is None


def test_cloudflare_availability_probe_uses_dedicated_vault_credentials(
    tmp_path, monkeypatch
):
    app, _ = make_app(tmp_path)
    app.vault.is_unlocked = True

    credentials = {
        "account_id": "a" * 32,
        "api_token": "test-cloudflare-token",
    }
    monkeypatch.setattr(
        app.vault,
        "get_cloudflare_credentials",
        lambda: credentials,
        raising=False,
    )

    adapter = app.engine.provider_registry.get("cloudflare")
    model = app.VERIFIED_CLOUDFLARE_MODELS[0]
    captured = {}

    async def fake_send_authenticated(request, supplied_credentials):
        captured["request"] = request
        captured["credentials"] = supplied_credentials
        return SimpleNamespace(
            content="OK",
            provider="cloudflare",
            model=model,
        )

    monkeypatch.setattr(
        adapter, "send_authenticated", fake_send_authenticated
    )

    available, diagnostic = app._probe_model_availability(
        "cloudflare", model
    )

    assert captured, (
        f"send_authenticated tidak terpanggil; diagnostic={diagnostic}"
    )
    assert available is True, f"Probe diagnostic: {diagnostic}"
    assert diagnostic == "confirmed"
    assert captured["request"].model == model
    assert captured["request"].message == "Reply with OK."
    assert captured["credentials"] == credentials


def test_cloudflare_model_menu_refreshes_and_renders_statuses(
    tmp_path, monkeypatch
):
    app, output = make_app(tmp_path, lines=("r", "0"))
    app.selected_provider = "cloudflare"

    probed = []

    def fake_probe(provider_id, model):
        probed.append((provider_id, model))
        return True, "confirmed"

    monkeypatch.setattr(
        app, "_probe_model_availability", fake_probe
    )

    app._menu_model()

    assert probed == [
        ("cloudflare", model)
        for model in app.VERIFIED_CLOUDFLARE_MODELS
    ]

    rendered = "\\n".join(output)
    assert "BELUM DIUJI" in rendered
    assert "TERSEDIA" in rendered
    assert "Refresh ketersediaan model" in rendered


def test_web_search_is_consumed_after_one_message_and_displays_sources(
    tmp_path, monkeypatch
):
    app, output = make_app(tmp_path)
    app.selected_provider = "gemini"
    app.selected_model = "gemini-3.1-flash-lite"
    captured = []

    monkeypatch.setattr(
        app,
        "_perform_client_web_search",
        lambda query: (
            "[CYHOEDDUSS WEB SEARCH RESULTS]\n1. Dokumentasi Python (https://docs.python.org/)",
            (("Dokumentasi Python", "https://docs.python.org/"),),
        ),
    )

    async def fake_send(provider_id, request):
        captured.append((provider_id, request))
        return ProviderResponse(
            provider=provider_id,
            model=request.model,
            content="Hasil pencarian",
        )

    monkeypatch.setattr(app.engine, "send", fake_send)

    app.handle_line("/search")
    assert app._search_pending is True

    app.handle_line("Cari perkembangan Python")
    assert captured[0][1].web_search is False
    assert "[CYHOEDDUSS WEB SEARCH RESULTS]" in (captured[0][1].system_instruction or "")
    assert app._search_pending is False
    assert "Hasil pencarian" in output
    assert any("Dokumentasi Python" in line for line in output)
    assert any("https://docs.python.org/" in line for line in output)

    app.handle_line("Pertanyaan biasa")
    assert captured[1][1].web_search is False
    assert "[CYHOEDDUSS WEB SEARCH RESULTS]" not in (captured[1][1].system_instruction or "")
    assert app._search_pending is False


def test_web_search_excludes_deepseek_web_and_consumes_activation(tmp_path):
    app, _ = make_app(tmp_path)
    app.selected_provider = "deepseek_web"
    app.selected_model = "deepseek-web"

    app.handle_line("/search")

    with pytest.raises(ValidationError, match="dikecualikan untuk deepseek_web"):
        app.handle_line("Cari informasi terbaru")

    assert app._search_pending is False


def test_web_search_uses_client_search_for_non_native_providers(
    tmp_path, monkeypatch
):
    app, output = make_app(tmp_path)
    app.selected_provider = "cloudflare"
    app.selected_model = app.VERIFIED_CLOUDFLARE_MODELS[0]
    captured = []

    monkeypatch.setattr(
        app,
        "_perform_client_web_search",
        lambda query: (
            "[CYHOEDDUSS WEB SEARCH RESULTS]\n1. Cloudflare Docs (https://developers.cloudflare.com/)",
            (("Cloudflare Docs", "https://developers.cloudflare.com/"),),
        ),
    )

    async def fake_send(provider_id, request):
        captured.append((provider_id, request))
        return ProviderResponse(
            provider=provider_id,
            model=request.model,
            content="Jawaban dengan hasil search",
        )

    monkeypatch.setattr(app.engine, "send", fake_send)

    app.handle_line("/search")
    app.handle_line("Apa itu Workers AI?")

    assert len(captured) == 1
    assert captured[0][0] == "cloudflare"
    assert captured[0][1].web_search is False
    assert "[CYHOEDDUSS WEB SEARCH RESULTS]" in (captured[0][1].system_instruction or "")
    assert app._search_pending is False
    assert "Jawaban dengan hasil search" in output
    assert any("https://developers.cloudflare.com/" in line for line in output)


def test_noninteractive_help_menu_keeps_text_help(tmp_path):
    app, output = make_app(
        tmp_path,
        lines=("/back",),
    )

    app._help_menu()

    rendered = "\n".join(output)
    assert "Bantuan CYHOEDDUSS-MNEMOS" in rendered
    assert "Pilih kategori perintah:" in rendered



@pytest.mark.parametrize(
    ("choice", "expected"),
    [("1", "plain"), ("2", "curses"), ("3", "web")],
)
def test_conversation_ui_menu_saves_selection(tmp_path, choice, expected):
    app, output = make_app(tmp_path, lines=(choice,))
    app._menu_conversation_ui()
    assert app.config.get("conversation_ui") == expected
    assert any("berlaku pada percakapan berikutnya" in line for line in output)

def test_persona_address_command_set_show_and_reset(tmp_path):
    manager = PersonaManager(
        database=SQLiteDatabase(tmp_path / "persona" / "nexus.db")
    )
    engine = CoreEngine(
        persona_manager=manager,
        vault_session_manager=FakeVault(),
    )
    app, output = make_app(tmp_path, engine=engine)

    app.handle_line("/persona address")
    assert "Belum diatur" in output[-1]

    app.handle_line("/persona address Partner Kerja")
    assert "berhasil disimpan" in output[-1]
    assert app.engine.persona_manager.user_address() == "Partner Kerja"

    app.handle_line("/persona address")
    assert "Partner Kerja" in output[-1]

    app.handle_line("/persona address reset")
    assert "direset" in output[-1]
    assert app.engine.persona_manager.user_address() is None


def test_main_menu_and_status_show_active_conversation_ui(tmp_path):
    app, outputs = make_app(tmp_path)
    app.config.update(conversation_ui="telegram")

    app._show_main_menu()
    assert any("Telegram Bot" in line for line in outputs)

    outputs.clear()
    app._status()
    assert any("Antarmuka          : Telegram Bot" in line for line in outputs)
