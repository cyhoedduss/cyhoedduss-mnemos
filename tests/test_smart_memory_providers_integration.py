import asyncio
import json
import pytest

from cyhoedduss.app import NexusApplication
from cyhoedduss.config import ConfigManager
from cyhoedduss.core import CoreEngine
from cyhoedduss.errors import ValidationError
from cyhoedduss.models import ProviderRequest, ProviderResponse
from cyhoedduss.providers.aihorde import AIHordeProviderAdapter
from cyhoedduss.providers.cloudflare import CloudflareProviderAdapter
from cyhoedduss.providers.deepseek_web import DeepSeekWebProviderAdapter
from cyhoedduss.providers.gemini import GeminiProviderAdapter
from cyhoedduss.providers.groq import GroqProviderAdapter
from cyhoedduss.providers.openrouter import OpenRouterProviderAdapter
from cyhoedduss.providers.powerbrain import PowerBrainProviderAdapter
from cyhoedduss.providers.zai import ZaiProviderAdapter
from cyhoedduss.vault_session import VaultSessionManager


SUPPORTED_ADAPTERS = [
    ("powerbrain", PowerBrainProviderAdapter, "gpt-5"),
    ("gemini", GeminiProviderAdapter, "gemini-3.1-flash-lite"),
    ("groq", GroqProviderAdapter, "openai/gpt-oss-20b"),
    ("openrouter", OpenRouterProviderAdapter, "openrouter/free"),
    ("zai", ZaiProviderAdapter, "glm-4.5-flash"),
    ("cloudflare", CloudflareProviderAdapter, "@cf/zai-org/glm-4.7-flash"),
    ("aihorde", AIHordeProviderAdapter, "koboldcpp/Inkling-2-Mini"),
]


class _FakeVault:
    def get(self, provider_id):
        return "offline-secret"

    def get_cloudflare_credentials(self):
        return {"account_id": "acct-123", "api_token": "tok-123"}

    def get_deepseek_web_token(self):
        return "ds-secret"


@pytest.mark.parametrize(
    "provider_id,adapter_cls,model",
    SUPPORTED_ADAPTERS,
)
def test_supported_providers_encode_memory_context_only_when_allowed(
    provider_id, adapter_cls, model
):
    adapter = adapter_cls()
    captured = []

    async def fake_send_authenticated(request, credential=None):
        if hasattr(adapter, "compatibility"):
            encoded = adapter.compatibility.encode_request(request)
            captured.append(json.dumps(encoded, ensure_ascii=False))
        else:
            captured.append(request.system_instruction or "")
        return ProviderResponse(
            provider=provider_id,
            model=request.model,
            content="OK",
        )

    adapter.send = fake_send_authenticated
    adapter.send_authenticated = fake_send_authenticated
    if hasattr(adapter, "send_anonymous"):
        adapter.send_anonymous = fake_send_authenticated

    engine = CoreEngine(vault_session_manager=_FakeVault())
    engine.register_provider(adapter)

    marker = "USER_PREFERS_INDONESIAN_OUTPUT"
    req = ProviderRequest(
        message="Halo",
        model=model,
        memory_context=marker,
    )

    asyncio.run(engine.send(provider_id, req))
    assert marker not in captured[-1]
    assert "[CYHOEDDUSS SMART MEMORY CONTEXT]" not in captured[-1]

    engine.permission_manager.set_permission(provider_id, "memory", True)
    asyncio.run(engine.send(provider_id, req))
    assert marker in captured[-1]
    assert "[CYHOEDDUSS SMART MEMORY CONTEXT]" in captured[-1]


def test_deepseek_web_never_receives_memory_context():
    adapter = DeepSeekWebProviderAdapter()
    captured = []

    async def fake_send_authenticated(request, credential=None):
        captured.append(request.system_instruction or "")
        return ProviderResponse(
            provider="deepseek_web",
            model=request.model,
            content="OK",
        )

    adapter.send_authenticated = fake_send_authenticated

    engine = CoreEngine(vault_session_manager=_FakeVault())
    engine.register_provider(adapter)
    engine.permission_manager.set_permission("deepseek_web", "memory", True)

    asyncio.run(
        engine.send(
            "deepseek_web",
            ProviderRequest(
                message="Halo",
                model="deepseek-web",
                memory_context="SECRET_MEMORY_MARKER",
            ),
        )
    )

    assert "SECRET_MEMORY_MARKER" not in captured[0]
    assert "[CYHOEDDUSS SMART MEMORY CONTEXT]" not in captured[0]


def test_app_smart_memory_allows_all_supported_providers_and_blocks_deepseek_web(
    tmp_path,
):
    passphrase = "vault-passphrase-123"
    secrets = iter([passphrase, passphrase, passphrase])
    vault = VaultSessionManager(tmp_path / "vault.json")
    engine = CoreEngine(vault_session_manager=vault)
    output = []

    app = NexusApplication(
        input_fn=lambda prompt: "",
        secret_fn=lambda prompt: next(secrets),
        output=output.append,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        color=False,
    )

    try:
        app.handle_line("/vault init")
        for provider_id, _, _ in SUPPORTED_ADAPTERS:
            app.selected_provider = provider_id
            app._provider_memory_command("on")
            assert engine.permission_manager.is_allowed(provider_id, "memory")

        app.selected_provider = "deepseek_web"
        with pytest.raises(ValidationError):
            app._provider_memory_command("on")
        assert not engine.permission_manager.is_allowed("deepseek_web", "memory")
    finally:
        app._close_smart_memory()
        vault.close()


def test_smart_memory_status_and_menu_display_all_providers(tmp_path):
    passphrase = "vault-passphrase-123"
    secrets = iter([passphrase, passphrase, passphrase])
    vault = VaultSessionManager(tmp_path / "vault.json")
    engine = CoreEngine(vault_session_manager=vault)
    output = []
    choices = iter(["0"])

    app = NexusApplication(
        input_fn=lambda prompt: next(choices),
        secret_fn=lambda prompt: next(secrets),
        output=output.append,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        color=False,
    )

    try:
        app.handle_line("/vault init")
        app.selected_provider = "openrouter"
        app._provider_memory_command("on")
        output.clear()

        app._provider_memory_command("status")
        rendered_status = "\n".join(output)
        assert "openrouter   : ON" in rendered_status
        assert "deepseek_web : TIDAK DIDUKUNG" in rendered_status

        output.clear()
        app._menu_smart_memory()
        rendered_menu = "\n".join(output)
        for pid in engine.list_providers():
            assert pid in rendered_menu
        assert "deepseek_web : TIDAK DIDUKUNG" in rendered_menu
    finally:
        app._close_smart_memory()
        vault.close()
