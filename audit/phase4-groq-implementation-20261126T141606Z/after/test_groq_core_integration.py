import asyncio
import json

import httpx
import pytest

from cyhoedduss.core import CoreEngine
from cyhoedduss.errors import ProviderError
from cyhoedduss.memory.manager import MemoryItem
from cyhoedduss.models import Persona, ProviderRequest
from cyhoedduss.providers.groq import GroqProviderAdapter
from cyhoedduss.providers.permissions import ProviderPermissionManager


class FakeVault:
    def __init__(self, credential="offline-groq-test-key"):
        self.credential = credential
        self.calls = []

    def get(self, provider_id):
        self.calls.append(provider_id)
        return self.credential


def make_groq_adapter(captured):
    async def handler(request):
        captured["headers"] = dict(request.headers)
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-integration",
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": "Groq offline response",
                    }
                }],
            },
        )

    return GroqProviderAdapter(
        httpx_transport=httpx.MockTransport(handler)
    )


def test_core_routes_groq_using_vault_credential():
    captured = {}
    vault = FakeVault()
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(make_groq_adapter(captured))

    response = asyncio.run(
        engine.send("groq", ProviderRequest("Hello", "test-model"))
    )

    assert response.provider == "groq"
    assert response.content == "Groq offline response"
    assert vault.calls == ["groq"]
    assert captured["headers"]["authorization"] == (
        "Bearer " + vault.credential
    )
    assert vault.credential not in json.dumps(captured["payload"])


def test_groq_core_keeps_persona_and_memory_default_denied():
    captured = {}
    vault = FakeVault()
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(make_groq_adapter(captured))

    persona = engine.persona_manager.create(
        Persona(
            name="Private Persona",
            instructions="Private persona instruction.",
        )
    )
    engine.persona_manager.select(persona.id)
    engine.memory_manager.add(MemoryItem("Private memory reference"))
    engine.memory_manager.set_enabled(True)

    asyncio.run(
        engine.send("groq", ProviderRequest("Hello", "test-model"))
    )

    serialized = json.dumps(captured["payload"])
    assert "Private persona instruction." not in serialized
    assert "Private memory reference" not in serialized


def test_groq_core_applies_persona_and_memory_permissions_independently():
    captured = {}
    vault = FakeVault()
    permissions = ProviderPermissionManager()
    engine = CoreEngine(
        vault_session_manager=vault,
        permission_manager=permissions,
    )
    engine.register_provider(make_groq_adapter(captured))

    persona = engine.persona_manager.create(
        Persona(
            name="Approved Persona",
            instructions="Approved persona instruction.",
        )
    )
    engine.persona_manager.select(persona.id)
    engine.memory_manager.add(MemoryItem("Approved memory reference"))
    engine.memory_manager.set_enabled(True)

    permissions.set_permission("groq", "persona", True)

    asyncio.run(
        engine.send("groq", ProviderRequest("Hello", "test-model"))
    )

    messages = captured["payload"]["messages"]
    serialized = json.dumps(messages)

    assert "Approved persona instruction." in serialized
    assert "Approved memory reference" not in serialized


def test_groq_core_rejects_missing_vault_credential_before_transport():
    adapter = GroqProviderAdapter(
        httpx_transport=httpx.MockTransport(
            lambda request: pytest.fail(
                "Transport must not run without a credential."
            )
        )
    )
    engine = CoreEngine()
    engine.register_provider(adapter)

    with pytest.raises(ProviderError):
        asyncio.run(
            engine.send("groq", ProviderRequest("Hello", "test-model"))
        )

    empty_vault = FakeVault(credential=None)
    engine = CoreEngine(vault_session_manager=empty_vault)
    engine.register_provider(adapter)

    with pytest.raises(ProviderError):
        asyncio.run(
            engine.send("groq", ProviderRequest("Hello", "test-model"))
        )
