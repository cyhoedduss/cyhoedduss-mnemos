import asyncio
import json

import httpx
import pytest

from cyhoedduss.core import CoreEngine
from cyhoedduss.errors import ProviderError
from cyhoedduss.models import Persona, ProviderRequest
from cyhoedduss.providers.cloudflare import CloudflareProviderAdapter
from cyhoedduss.providers.permissions import ProviderPermissionManager


ACCOUNT_ID = "b" * 32
CREDENTIALS = {
    "account_id": ACCOUNT_ID,
    "api_token": "offline-cloudflare-core-token",
}
MODEL = "@cf/zai-org/glm-4.7-flash"


class FakeCloudflareVault:
    def __init__(self, credentials=CREDENTIALS):
        self.credentials = credentials
        self.calls = []

    def get_cloudflare_credentials(self):
        self.calls.append("cloudflare")
        return self.credentials

    def get(self, provider_id):
        pytest.fail("Cloudflare must use its dedicated Vault getter.")


def make_adapter(captured):
    async def handler(request):
        captured["headers"] = dict(request.headers)
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "cf-core-test",
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": "Cloudflare Core response",
                    }
                }],
                "usage": {
                    "prompt_tokens": 4,
                    "completion_tokens": 6,
                    "total_tokens": 10,
                },
            },
        )

    return CloudflareProviderAdapter(
        httpx_transport=httpx.MockTransport(handler)
    )


def test_core_routes_cloudflare_using_structured_vault_credentials():
    captured = {}
    vault = FakeCloudflareVault()
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(make_adapter(captured))

    response = asyncio.run(
        engine.send("cloudflare", ProviderRequest("Hello", MODEL))
    )

    assert response.provider == "cloudflare"
    assert response.content == "Cloudflare Core response"
    assert response.usage.total_tokens == 10
    assert vault.calls == ["cloudflare"]
    assert captured["headers"]["authorization"] == (
        "Bearer " + CREDENTIALS["api_token"]
    )
    assert CREDENTIALS["api_token"] not in json.dumps(
        captured["payload"]
    )


def test_core_cloudflare_persona_permission_includes_persona_instruction():
    captured = {}
    vault = FakeCloudflareVault()
    permissions = ProviderPermissionManager()
    engine = CoreEngine(
        vault_session_manager=vault,
        permission_manager=permissions,
    )
    engine.register_provider(make_adapter(captured))

    persona = engine.persona_manager.create(
        Persona(
            name="Approved Cloudflare Persona",
            instructions="Cloudflare persona test instruction.",
        )
    )
    engine.persona_manager.select(persona.id)

    # Persona tidak dikirim sebelum izin diberikan.
    asyncio.run(
        engine.send("cloudflare", ProviderRequest("Hello", MODEL))
    )
    assert "Cloudflare persona test instruction." not in json.dumps(
        captured["payload"]
    )

    permissions.set_permission("cloudflare", "persona", True)
    asyncio.run(
        engine.send("cloudflare", ProviderRequest("Hello", MODEL))
    )

    messages = captured["payload"]["messages"]
    assert any(
        message["role"] == "system"
        and "Cloudflare persona test instruction." in message["content"]
        for message in messages
    )


@pytest.mark.parametrize("credentials", [
    None,
    {},
    {"account_id": ACCOUNT_ID, "api_token": ""},
    {"account_id": "invalid", "api_token": "token"},
    {"account_id": ACCOUNT_ID, "api_token": "token", "extra": "value"},
])
def test_core_rejects_invalid_cloudflare_vault_credentials(credentials):
    vault = FakeCloudflareVault(credentials)
    adapter = CloudflareProviderAdapter(
        httpx_transport=httpx.MockTransport(
            lambda request: pytest.fail(
                "Transport must not run with invalid credentials."
            )
        )
    )
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(adapter)

    with pytest.raises(ProviderError):
        asyncio.run(
            engine.send("cloudflare", ProviderRequest("Hello", MODEL))
        )


def test_core_cloudflare_streams_using_structured_credentials():
    captured = {}
    chunks = []

    async def handler(request):
        captured["payload"] = json.loads(request.content)
        events = [
            {
                "id": "cf-core-stream",
                "choices": [{"delta": {"content": "Cloudflare "}}],
            },
            {
                "id": "cf-core-stream",
                "choices": [{"delta": {"content": "stream"}}],
            },
        ]
        body = "".join(
            f"data: {json.dumps(event)}\n\n" for event in events
        )
        return httpx.Response(200, text=body + "data: [DONE]\n\n")

    vault = FakeCloudflareVault()
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(
        CloudflareProviderAdapter(
            httpx_transport=httpx.MockTransport(handler)
        )
    )

    response = asyncio.run(
        engine.send_stream(
            "cloudflare",
            ProviderRequest("Hello", MODEL),
            chunks.append,
        )
    )

    assert response.content == "Cloudflare stream"
    assert chunks == ["Cloudflare ", "stream"]
    assert captured["payload"]["stream"] is True
    assert vault.calls == ["cloudflare"]
