import asyncio
import json

import httpx

from cyhoedduss.core import CoreEngine
from cyhoedduss.models import ProviderRequest
from cyhoedduss.providers.openrouter import OpenRouterProviderAdapter


class FakeVault:
    def __init__(self):
        self.calls = []

    def get(self, provider_id):
        self.calls.append(provider_id)
        return "offline-openrouter-secret"


def test_core_routes_openrouter_credential_and_privacy_policy():
    captured = {}
    vault = FakeVault()

    async def handler(request):
        captured["headers"] = dict(request.headers)
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "or-core-test",
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": "OpenRouter offline response",
                    }
                }],
            },
        )

    adapter = OpenRouterProviderAdapter(
        httpx_transport=httpx.MockTransport(handler)
    )
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(adapter)

    response = asyncio.run(
        engine.send(
            "openrouter",
            ProviderRequest("Hello", "openai/gpt-oss-120b"),
        )
    )

    assert response.provider == "openrouter"
    assert response.content == "OpenRouter offline response"
    assert vault.calls == ["openrouter"]
    assert captured["headers"]["authorization"] == (
        "Bearer offline-openrouter-secret"
    )
    assert captured["payload"]["provider"] == {
        "data_collection": "deny",
        "zdr": True,
    }
    assert "offline-openrouter-secret" not in json.dumps(
        captured["payload"]
    )
