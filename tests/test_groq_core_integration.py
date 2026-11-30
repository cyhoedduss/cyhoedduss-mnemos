import asyncio
import json

import httpx
import pytest

from cyhoedduss.core import CoreEngine
from cyhoedduss.app import NexusApplication
from cyhoedduss.config import ConfigManager
from cyhoedduss.errors import ProviderError
from cyhoedduss.models import Persona, ProviderRequest
from cyhoedduss.models import TokenUsage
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
                "usage": {
                    "prompt_tokens": 12,
                    "completion_tokens": 8,
                    "total_tokens": 20,
                    "completion_tokens_details": {
                        "reasoning_tokens": 2
                    },
                },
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


def test_groq_core_keeps_persona_default_denied():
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

    asyncio.run(
        engine.send("groq", ProviderRequest("Hello", "test-model"))
    )

    serialized = json.dumps(captured["payload"])
    assert "Private persona instruction." not in serialized



def test_groq_core_applies_persona_permission_explicitly():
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
    permissions.set_permission("groq", "persona", True)

    asyncio.run(
        engine.send("groq", ProviderRequest("Hello", "test-model"))
    )

    messages = captured["payload"]["messages"]
    assert "Approved persona instruction." in json.dumps(messages)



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



@pytest.mark.parametrize("model", [
    "openai/gpt-oss-20b",
    "openai/gpt-oss-120b",
    "qwen/qwen3.8-27b",
])
def test_nexus_groq_menu_chat_and_token_usage(tmp_path, model):
    captured = {}
    vault = FakeVault()
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(make_groq_adapter(captured))
    output = []
    selections = []

    app = NexusApplication(
        input_fn=lambda prompt: selections.pop(0),
        secret_fn=lambda prompt: "",
        output=output.append,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        color=False,
    )

    assert "groq" in engine.list_providers()
    selections.extend((
        str(engine.list_providers().index("groq") + 1),
        str(app.VERIFIED_GROQ_MODELS.index(model) + 1),
        "",  # Enter untuk menutup hasil pemilihan model
    ))
    app._menu_provider()
    app.handle_line("NEXUS Groq integration test")

    assert app.selected_provider == "groq"
    assert app.selected_model == model
    assert app.connection_status == "ONLINE"
    assert app.connected_provider == "groq"
    assert app.connected_model == model
    assert "Groq offline response" in output
    assert any("input=12" in line for line in output)
    assert any("output=8" in line for line in output)
    assert not any("thoughts=2" in line for line in output)
    assert any("total=20" in line for line in output)
    assert vault.calls == ["groq"]
    assert captured["payload"]["model"] == model
    assert vault.credential not in json.dumps(captured["payload"])


def test_core_streams_groq_using_vault_and_persona_permission():
    captured = {}
    chunks = []
    vault = FakeVault()
    permissions = ProviderPermissionManager()

    async def handler(request):
        captured["headers"] = dict(request.headers)
        captured["payload"] = json.loads(request.content)
        events = [
            {
                "id": "chatcmpl-core-stream",
                "choices": [{"delta": {"content": "Jawaban "}}],
            },
            {
                "id": "chatcmpl-core-stream",
                "choices": [{"delta": {"content": "stream Groq"}}],
            },
            {
                "id": "chatcmpl-core-stream",
                "choices": [],
                "usage": {
                    "prompt_tokens": 7,
                    "completion_tokens": 3,
                    "total_tokens": 10,
                },
            },
        ]
        body = "".join(
            f"data: {json.dumps(event)}\n\n" for event in events
        )
        return httpx.Response(200, text=body + "data: [DONE]\n\n")

    adapter = GroqProviderAdapter(
        httpx_transport=httpx.MockTransport(handler)
    )
    engine = CoreEngine(
        vault_session_manager=vault,
        permission_manager=permissions,
    )
    engine.register_provider(adapter)

    persona = engine.persona_manager.create(
        Persona(name="Approved", instructions="Persona streaming approved.")
    )
    engine.persona_manager.select(persona.id)
    permissions.set_permission("groq", "persona", True)

    response = asyncio.run(
        engine.send_stream(
            "groq",
            ProviderRequest("Halo", "test-model"),
            chunks.append,
        )
    )

    assert chunks == ["Jawaban ", "stream Groq"]
    assert response.content == "Jawaban stream Groq"
    assert response.request_id == "chatcmpl-core-stream"
    assert response.usage.total_tokens == 10
    assert vault.calls == ["groq"]
    assert captured["headers"]["authorization"] == "Bearer " + vault.credential
    assert captured["payload"]["stream"] is True
    assert "Persona streaming approved." in json.dumps(
        captured["payload"]["messages"]
    )
    assert vault.credential not in json.dumps(captured["payload"])
    assert "stream_options" in captured["payload"]


def test_core_streaming_without_smart_memory():
    captured = {}
    vault = FakeVault()

    async def handler(request):
        captured["payload"] = json.loads(request.content)
        event = {
            "choices": [{"delta": {"content": "Streaming response"}}]
        }
        return httpx.Response(
            200,
            text=f"data: {json.dumps(event)}\n\ndata: [DONE]\n\n",
        )

    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(
        GroqProviderAdapter(
            httpx_transport=httpx.MockTransport(handler)
        )
    )

    response = asyncio.run(
        engine.send_stream(
            "groq",
            ProviderRequest("Hello", "test-model"),
            lambda chunk: None,
        )
    )

    assert response.content == "Streaming response"
    assert captured["payload"]["stream"] is True
