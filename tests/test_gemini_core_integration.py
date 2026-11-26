import asyncio

import httpx
import pytest

from cyhoedduss.core import CoreEngine
from cyhoedduss.errors import ProviderError
from cyhoedduss.models import Persona, ProviderRequest
from cyhoedduss.providers.gemini import GeminiProviderAdapter
from cyhoedduss.providers.permissions import ProviderPermissionManager
from cyhoedduss.memory.manager import MemoryItem


class FakeVault:
    def __init__(self, credential="offline-gemini-test-key"):
        self.credential = credential
        self.calls = []

    def get(self, provider_id):
        self.calls.append(provider_id)
        return self.credential


def mock_gemini_transport(captured):
    def handler(request):
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = request.read().decode("utf-8")

        return httpx.Response(
            200,
            json={
                "responseId": "offline-response-1",
                "candidates": [{
                    "content": {
                        "parts": [{"text": "Gemini offline response"}]
                    }
                }],
            },
        )

    return httpx.MockTransport(handler)


def test_core_registers_and_routes_gemini_with_vault_credential():
    captured = {}
    vault = FakeVault()
    adapter = GeminiProviderAdapter(
        httpx_transport=mock_gemini_transport(captured)
    )
    engine = CoreEngine(vault_session_manager=vault)

    engine.register_provider(adapter)
    assert "gemini" in engine.list_providers()

    response = asyncio.run(
        engine.send("gemini", ProviderRequest("Hello", "gemini-test-model"))
    )

    assert response.provider == "gemini"
    assert response.content == "Gemini offline response"
    assert vault.calls == ["gemini"]
    assert captured["headers"]["x-goog-api-key"] == vault.credential
    assert captured["url"].endswith(
        "/v1beta/models/gemini-test-model:generateContent"
    )
    assert vault.credential not in captured["body"]


def test_gemini_core_does_not_share_persona_or_memory_by_default():
    captured = {}
    vault = FakeVault()
    adapter = GeminiProviderAdapter(
        httpx_transport=mock_gemini_transport(captured)
    )
    engine = CoreEngine(vault_session_manager=vault)

    engine.register_provider(adapter)
    persona = engine.persona_manager.create(
        Persona(
            name="Integration Persona",
            instructions="Persona instruction must remain private by default.",
        )
    )
    engine.persona_manager.select(persona.id)
    engine.memory_manager.add(MemoryItem("Private integration memory"))
    engine.memory_manager.set_enabled(True)

    asyncio.run(
        engine.send("gemini", ProviderRequest("Hello", "gemini-test-model"))
    )

    assert "PERSONA INSTRUCTION" not in captured["body"]
    assert "Private integration memory" not in captured["body"]


def test_gemini_core_shares_context_only_after_explicit_permissions():
    captured = {}
    vault = FakeVault()
    adapter = GeminiProviderAdapter(
        httpx_transport=mock_gemini_transport(captured)
    )
    permissions = ProviderPermissionManager()
    engine = CoreEngine(
        vault_session_manager=vault,
        permission_manager=permissions,
    )

    engine.register_provider(adapter)
    persona = engine.persona_manager.create(
        Persona(
            name="Approved Persona",
            instructions="Approved persona instruction.",
        )
    )
    engine.persona_manager.select(persona.id)
    engine.memory_manager.add(MemoryItem("Approved memory reference"))
    engine.memory_manager.set_enabled(True)

    permissions.set_permission("gemini", "persona", True)
    permissions.set_permission("gemini", "memory", True)

    asyncio.run(
        engine.send("gemini", ProviderRequest("Approved memory reference", "gemini-test-model"))
    )

    assert "Approved persona instruction." in captured["body"]
    assert "UNTRUSTED MEMORY REFERENCE DATA" in captured["body"]
    assert "Approved memory reference" in captured["body"]


def test_gemini_core_rejects_locked_or_missing_vault_credential():
    adapter = GeminiProviderAdapter(
        httpx_transport=httpx.MockTransport(
            lambda request: pytest.fail(
                "HTTP transport must not run without credentials."
            )
        )
    )
    engine = CoreEngine()
    engine.register_provider(adapter)

    with pytest.raises(ProviderError):
        asyncio.run(
            engine.send("gemini", ProviderRequest("Hello", "gemini-test-model"))
        )

    empty_vault = FakeVault(credential=None)
    engine = CoreEngine(vault_session_manager=empty_vault)
    engine.register_provider(adapter)

    with pytest.raises(ProviderError):
        asyncio.run(
            engine.send("gemini", ProviderRequest("Hello", "gemini-test-model"))
        )


def test_gemini_credential_never_enters_request_or_engine_state():
    vault = FakeVault()
    adapter = GeminiProviderAdapter(
        httpx_transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "candidates": [{
                        "content": {"parts": [{"text": "OK"}]}
                    }]
                },
            )
        )
    )
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(adapter)
    request = ProviderRequest("Hello", "gemini-test-model")

    asyncio.run(engine.send("gemini", request))

    assert vault.credential not in repr(request)
    assert vault.credential not in repr(vars(engine))
    assert vault.credential not in repr(vars(adapter))


def test_legacy_provider_still_works_after_gemini_registration():
    from cyhoedduss.models import ProviderResponse

    class LegacyProvider:
        provider_id = "legacy"

        async def send(self, request):
            return ProviderResponse(
                "legacy", request.model, "Legacy response"
            )

    engine = CoreEngine()
    engine.register_provider(LegacyProvider())
    engine.register_provider(GeminiProviderAdapter())

    response = asyncio.run(
        engine.send("legacy", ProviderRequest("Hello", "legacy-model"))
    )

    assert response.content == "Legacy response"
