import httpx
import pytest

from cyhoedduss.app import NexusApplication
from cyhoedduss.config import ConfigManager
from cyhoedduss.core import CoreEngine
from cyhoedduss.errors import ValidationError
from cyhoedduss.vault_session import VaultSessionManager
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


def test_help_does_not_advertise_memory_persona_or_history(tmp_path):
    app, output = make_app(tmp_path)
    app.handle_line("/help")
    rendered = "\n".join(output).lower()
    assert "/memory" not in rendered
    assert "/persona" not in rendered
    assert "/history" not in rendered
    assert "/provider select" in rendered


def test_model_list_requires_gemini_provider_and_unlocked_vault(tmp_path):
    app, _ = make_app(tmp_path)
    with pytest.raises(ValidationError):
        app.handle_line("/model list")

    app.handle_line("/provider select gemini")
    with pytest.raises(ValidationError, match="Vault"):
        app.handle_line("/model list")


def test_model_list_displays_only_generate_content_models(tmp_path):
    class UnlockedFakeVault(FakeVault):
        is_unlocked = True

        def get(self, provider):
            assert provider == "gemini"
            return "test-secret"

    def handler(request):
        assert request.headers["x-goog-api-key"] == "test-secret"
        return httpx.Response(200, json={
            "models": [
                {
                    "name": "models/gemini-flash-test",
                    "displayName": "Gemini Flash Test",
                    "inputTokenLimit": 10000,
                    "outputTokenLimit": 2000,
                    "supportedGenerationMethods": ["generateContent"],
                },
                {
                    "name": "models/gemini-embedding-test",
                    "supportedGenerationMethods": ["embedContent"],
                },
                {
                    "name": "models/gemini-invalid",
                    "supportedGenerationMethods": ["generateContent"],
                },
            ]
        })

    vault = UnlockedFakeVault()
    vault.is_unlocked = True
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(
        GeminiProviderAdapter(httpx_transport=httpx.MockTransport(handler))
    )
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

    app.handle_line("/provider select gemini")
    app.handle_line("/model list")
    rendered = "\\n".join(output)

    assert "gemini-flash-test" in rendered
    assert "Gemini Flash Test" in rendered
    assert "input≤10,000" in rendered
    assert "output≤2,000" in rendered
    assert "gemini-embedding-test" not in rendered
    assert "test-secret" not in rendered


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
    assert "LOCKED" in rendered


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
    assert any("thoughts=2" in line for line in output)
    assert any("total=20" in line for line in output)


def test_vault_init_add_list_and_remove_with_real_session(tmp_path):
    phrase = "correct horse battery staple"
    secret_values = iter([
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
