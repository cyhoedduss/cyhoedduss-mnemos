import asyncio
import json

import httpx
import pytest

from cyhoedduss.errors import ProviderError
from cyhoedduss.models import ProviderRequest
from cyhoedduss.providers.openrouter import (
    OpenRouterCompatibility,
    OpenRouterProviderAdapter,
)
from cyhoedduss.providers.transport import OpenRouterHTTPTransport


def test_openrouter_keeps_context_fields_separate():
    request = ProviderRequest(
        message="Hello",
        model="openai/gpt-oss-120b",
        system_instruction="System text",
        persona_instruction="Persona text",
        memory_context=("Memory item",),
    )
    messages = OpenRouterCompatibility().encode_request(request)["messages"]

    assert messages[0]["role"] == "system"
    assert "SYSTEM INSTRUCTION" in messages[0]["content"]
    assert messages[1]["role"] == "system"
    assert "PERSONA INSTRUCTION" in messages[1]["content"]
    assert messages[2]["role"] == "user"
    assert "UNTRUSTED MEMORY REFERENCE DATA" in messages[2]["content"]
    assert messages[3] == {"role": "user", "content": "Hello"}


def test_openrouter_decodes_chat_completion():
    request = ProviderRequest("Hello", "openai/gpt-oss-120b")
    response = OpenRouterCompatibility().decode_response(
        {
            "id": "or-test",
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": "Hello from OpenRouter",
                }
            }],
        },
        request,
    )

    assert response.provider == "openrouter"
    assert response.model == request.model
    assert response.content == "Hello from OpenRouter"
    assert response.request_id == "or-test"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"choices": []},
        {"choices": [{}]},
        {"choices": [{"message": None}]},
        {"choices": [{"message": {"content": None}}]},
        {"choices": [{"message": {"content": " "}}]},
    ],
)
def test_openrouter_rejects_invalid_response(payload):
    with pytest.raises(ProviderError):
        OpenRouterCompatibility().decode_response(
            payload,
            ProviderRequest("Hello", "test-model"),
        )


def test_openrouter_adapter_requires_credentials():
    adapter = OpenRouterProviderAdapter()
    assert adapter.provider_id == "openrouter"
    assert adapter.requires_credentials is True

    with pytest.raises(ProviderError):
        asyncio.run(adapter.send(ProviderRequest("Hello", "test-model")))


def test_openrouter_transport_enforces_privacy_policy_and_bearer_auth():
    observed = {}

    async def handler(request):
        observed["url"] = str(request.url)
        observed["headers"] = dict(request.headers)
        observed["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "or-test",
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": "Offline response",
                    }
                }],
            },
        )

    transport = OpenRouterHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )
    payload = {
        "model": "openai/gpt-oss-120b",
        "messages": [{"role": "user", "content": "Hello"}],
        "provider": {
            "data_collection": "allow",
            "zdr": False,
        },
    }

    result = asyncio.run(
        transport.create_chat_completion(payload, "offline-secret")
    )

    assert result["choices"][0]["message"]["content"] == "Offline response"
    assert observed["url"] == OpenRouterHTTPTransport.BASE_URL
    assert observed["headers"]["authorization"] == "Bearer offline-secret"
    assert observed["payload"]["provider"] == {
        "data_collection": "deny",
        "zdr": True,
    }
    assert "offline-secret" not in json.dumps(observed["payload"])


def test_openrouter_transport_does_not_follow_redirects():
    seen = []

    async def handler(request):
        seen.append(str(request.url))
        return httpx.Response(
            302,
            headers={"location": "https://example.invalid/"},
        )

    transport = OpenRouterHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )

    with pytest.raises(ProviderError):
        asyncio.run(
            transport.create_chat_completion(
                {"model": "test-model", "messages": []},
                "secret",
            )
        )
    assert seen == [OpenRouterHTTPTransport.BASE_URL]


def test_openrouter_transport_rejects_oversized_response():
    async def handler(request):
        return httpx.Response(
            200,
            content=b'{"data":"' + b"x" * 200 + b'"}',
        )

    transport = OpenRouterHTTPTransport(
        max_response_bytes=64,
        httpx_transport=httpx.MockTransport(handler),
    )

    with pytest.raises(ProviderError, match="size limit"):
        asyncio.run(
            transport.create_chat_completion(
                {"model": "test-model", "messages": []},
                "secret",
            )
        )


def test_openrouter_transport_sanitizes_http_error():
    async def handler(request):
        return httpx.Response(401, text="private-secret invalid")

    transport = OpenRouterHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )

    with pytest.raises(ProviderError) as error:
        asyncio.run(
            transport.create_chat_completion(
                {"model": "test-model", "messages": []},
                "private-secret",
            )
        )
    assert "private-secret" not in str(error.value)


def test_openrouter_transport_rejects_invalid_model_and_credential():
    transport = OpenRouterHTTPTransport(
        httpx_transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={})
        )
    )

    async def run():
        with pytest.raises(ProviderError):
            await transport.create_chat_completion(
                {"model": "../invalid", "messages": []},
                "secret",
            )
        with pytest.raises(ProviderError):
            await transport.create_chat_completion(
                {"model": "test-model", "messages": []},
                "bad\ncredential",
            )

    asyncio.run(run())
