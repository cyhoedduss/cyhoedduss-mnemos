import pytest

from cyhoedduss.models import ProviderRequest
from cyhoedduss.providers.aihorde import (
    AIHORDE_MODELS,
    AIHordeCompatibility,
    AIHordeProviderAdapter,
)


def test_catalog_has_13_unique_models():
    assert len(AIHORDE_MODELS) == 13
    assert len(set(AIHORDE_MODELS)) == 13


def test_anonymous_mode_is_default():
    adapter = AIHordeProviderAdapter()
    assert adapter.requires_credentials is False


def test_api_key_mode_requires_credentials():
    adapter = AIHordeProviderAdapter(auth_mode="api_key")
    assert adapter.requires_credentials is True


def test_unknown_auth_mode_is_rejected():
    with pytest.raises((ValueError, TypeError)):
        AIHordeProviderAdapter(auth_mode="unknown")


def test_encode_request_includes_system_persona_and_user_messages():
    request = ProviderRequest(
        message="Halo",
        model=AIHORDE_MODELS[0],
        system_instruction="Jawab singkat",
        persona_instruction="Instruksi persona",
    )
    payload = AIHordeCompatibility().encode_request(request)

    assert payload["model"] == AIHORDE_MODELS[0]
    assert payload["messages"] == [
        {
            "role": "system",
            "content": (
                "[CYHOEDDUSS SYSTEM INSTRUCTION]\\nJawab singkat"
            ),
        },
        {
            "role": "system",
            "content": (
                "[CYHOEDDUSS PERSONA INSTRUCTION]\\nInstruksi persona"
            ),
        },
        {"role": "user", "content": "Halo"},
    ]


def test_decode_openai_response():
    request = ProviderRequest(message="Halo", model=AIHORDE_MODELS[0])
    result = AIHordeCompatibility().decode_response(
        {
            "id": "test-request",
            "choices": [{"message": {"content": "Hai!"}}],
            "usage": {
                "prompt_tokens": 3,
                "completion_tokens": 2,
                "total_tokens": 5,
            },
        },
        request,
    )

    assert result.content == "Hai!"
    assert result.request_id == "test-request"
    assert result.usage.total_tokens == 5


def test_decode_rejects_missing_choices():
    request = ProviderRequest(message="Halo", model=AIHORDE_MODELS[0])
    with pytest.raises(Exception):
        AIHordeCompatibility().decode_response({}, request)


def test_transport_uses_ai_horde_endpoint():
    from cyhoedduss.providers.aihorde import AIHordeHTTPTransport

    assert AIHordeHTTPTransport.BASE_URL == (
        "https://oai.aihorde.net/v1/chat/completions"
    )


def test_transport_inherits_hardened_groq_transport():
    from cyhoedduss.providers.aihorde import AIHordeHTTPTransport
    from cyhoedduss.providers.transport import GroqHTTPTransport

    assert issubclass(AIHordeHTTPTransport, GroqHTTPTransport)


def test_app_registers_ai_horde_with_persona():
    from cyhoedduss.app import NexusApplication

    class FakeEngine:
        def __init__(self):
            self.providers = {}
            self.permissions = {}

            class PermissionManager:
                def __init__(inner):
                    inner.owner = self

                def set_permission(inner, provider, permission, enabled):
                    inner.owner.permissions[(provider, permission)] = enabled

            self.permission_manager = PermissionManager()

        def list_providers(self):
            return list(self.providers)

        def register_provider(self, adapter):
            self.providers[adapter.provider_id] = adapter

    engine = FakeEngine()
    app = NexusApplication.__new__(NexusApplication)
    app.engine = engine

    app._register_available_providers()

    adapter = engine.providers["aihorde"]
    assert adapter.requires_credentials is False
    assert engine.permissions.get(("aihorde", "persona")) is True


def test_app_auth_dispatch_switches_ai_horde_modes():
    from cyhoedduss.app import NexusApplication
    from cyhoedduss.commands import CommandProcessor
    from cyhoedduss.providers.aihorde import AIHordeProviderAdapter

    adapter = AIHordeProviderAdapter()

    class Registry:
        def get(self, provider):
            return adapter if provider == "aihorde" else None

    class FakeEngine:
        provider_registry = Registry()

    app = NexusApplication.__new__(NexusApplication)
    app.engine = FakeEngine()
    app.commands = CommandProcessor()
    app.selected_provider = "aihorde"
    app.connection_status = "ONLINE"
    app.connection_detail = ""
    app.connected_provider = "aihorde"
    app.connected_model = "test-model"
    app.output = lambda message: None

    assert adapter.requires_credentials is False

    app.handle_line("/provider auth api_key")
    assert adapter.auth_mode == "api_key"
    assert adapter.requires_credentials is True
    assert app.connection_status == "OFFLINE"

    app.handle_line("/provider auth anonymous")
    assert adapter.auth_mode == "anonymous"
    assert adapter.requires_credentials is False


def test_app_rejects_ai_horde_auth_for_other_provider():
    from cyhoedduss.app import NexusApplication
    from cyhoedduss.commands import CommandProcessor
    from cyhoedduss.errors import ValidationError

    app = NexusApplication.__new__(NexusApplication)
    app.commands = CommandProcessor()
    app.selected_provider = "groq"

    try:
        app.handle_line("/provider auth api_key")
    except ValidationError:
        pass
    else:
        raise AssertionError("Non-AI-Horde auth command should be rejected")


def test_aihorde_model_catalog_get_with_mock():
    import asyncio
    import httpx

    from cyhoedduss.providers.aihorde import AIHordeHTTPTransport

    def handler(request):
        assert request.method == "GET"
        assert request.url.path == "/v1/models"
        assert request.headers["Authorization"] == "Bearer test-key"
        return httpx.Response(
            200,
            json={"data": [{"id": "Qwen/Qwen3.8-Flash-Next"}]},
        )

    transport = AIHordeHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )
    result = asyncio.run(transport.list_models("test-key"))

    assert result == [{"id": "Qwen/Qwen3.8-Flash-Next"}]


def test_aihorde_model_catalog_rejects_http_error_without_secret():
    import asyncio
    import httpx
    import pytest

    from cyhoedduss.errors import ProviderError
    from cyhoedduss.providers.aihorde import AIHordeHTTPTransport

    transport = AIHordeHTTPTransport(
        httpx_transport=httpx.MockTransport(
            lambda request: httpx.Response(
                403, text="test-secret denied"
            )
        )
    )

    with pytest.raises(ProviderError) as error:
        asyncio.run(transport.list_models("test-secret"))

    assert "test-secret" not in str(error.value)


def test_aihorde_model_catalog_rejects_oversized_response():
    import asyncio
    import httpx
    import pytest

    from cyhoedduss.errors import ProviderError
    from cyhoedduss.providers.aihorde import AIHordeHTTPTransport

    transport = AIHordeHTTPTransport(
        max_response_bytes=20,
        httpx_transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, content=b'{"data":[{"id":"too-large"}]}'
            )
        ),
    )

    with pytest.raises(ProviderError, match="size limit"):
        asyncio.run(transport.list_models("test-key"))


def test_aihorde_adapter_catalog_uses_anonymous_key():
    import asyncio

    from cyhoedduss.providers.aihorde import AIHordeProviderAdapter

    adapter = AIHordeProviderAdapter()
    captured = []

    async def fake_list_models(credential):
        captured.append(credential)
        return [{"id": "test-model"}]

    adapter.transport.list_models = fake_list_models

    result = asyncio.run(adapter.list_models())

    assert result == [{"id": "test-model"}]
    assert captured == ["0000000000"]


def test_aihorde_adapter_catalog_uses_vault_credential():
    import asyncio

    from cyhoedduss.providers.aihorde import AIHordeProviderAdapter

    adapter = AIHordeProviderAdapter(auth_mode="api_key")
    captured = []

    async def fake_list_models(credential):
        captured.append(credential)
        return [{"id": "test-model"}]

    adapter.transport.list_models = fake_list_models

    result = asyncio.run(adapter.list_models("vault-test-key"))

    assert result == [{"id": "test-model"}]
    assert captured == ["vault-test-key"]


def test_aihorde_adapter_catalog_rejects_missing_vault_credential():
    import asyncio
    import pytest

    from cyhoedduss.errors import ProviderError
    from cyhoedduss.providers.aihorde import AIHordeProviderAdapter

    adapter = AIHordeProviderAdapter(auth_mode="api_key")

    with pytest.raises(ProviderError, match="unavailable from Vault"):
        asyncio.run(adapter.list_models())
