import asyncio
import json

import httpx
import pytest

from cyhoedduss.errors import ProviderError, ProviderHTTPError
from cyhoedduss.models import ProviderRequest
from cyhoedduss.providers.cloudflare import (
    CloudflareCompatibility,
    CloudflareProviderAdapter,
)
from cyhoedduss.providers.cloudflare_transport import (
    CLOUDFLARE_MODELS,
    CloudflareHTTPTransport,
)


ACCOUNT_ID = "a" * 32
CREDENTIALS = {
    "account_id": ACCOUNT_ID,
    "api_token": "offline-cloudflare-test-token",
}


def test_cloudflare_model_allowlist_is_exact():
    assert CLOUDFLARE_MODELS == (
        "@cf/zai-org/glm-4.7-flash",
        "@cf/google/gemma-4-26b-a4b-it",
    )


def test_cloudflare_encode_request_includes_system_and_persona():
    request = ProviderRequest(
        message="Halo",
        model=CLOUDFLARE_MODELS[0],
        system_instruction="System instruction",
        persona_instruction="Approved persona",
    )

    payload = CloudflareCompatibility().encode_request(request)

    assert payload["model"] == CLOUDFLARE_MODELS[0]
    assert payload["messages"] == [
        {
            "role": "system",
            "content": "[CYHOEDDUSS SYSTEM INSTRUCTION]\nSystem instruction",
        },
        {
            "role": "system",
            "content": "[CYHOEDDUSS PERSONA INSTRUCTION]\nApproved persona",
        },
        {"role": "user", "content": "Halo"},
    ]


def test_cloudflare_decode_response_and_usage():
    request = ProviderRequest("Halo", CLOUDFLARE_MODELS[0])
    response = CloudflareCompatibility().decode_response(
        {
            "id": "cf-test-id",
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": "Jawaban Cloudflare",
                }
            }],
            "usage": {
                "prompt_tokens": 10,
                "completion_tokens": 20,
                "total_tokens": 30,
            },
        },
        request,
    )

    assert response.provider == "cloudflare"
    assert response.model == CLOUDFLARE_MODELS[0]
    assert response.content == "Jawaban Cloudflare"
    assert response.request_id == "cf-test-id"
    assert response.usage.prompt_tokens == 10
    assert response.usage.completion_tokens == 20
    assert response.usage.total_tokens == 30


@pytest.mark.parametrize("credentials", [
    None,
    {},
    {"account_id": "invalid", "api_token": "token"},
    {"account_id": ACCOUNT_ID, "api_token": ""},
    {"account_id": ACCOUNT_ID, "api_token": "bad\nheader"},
    {
        "account_id": ACCOUNT_ID,
        "api_token": "token",
        "unexpected": "field",
    },
])
def test_cloudflare_rejects_invalid_credentials(credentials):
    transport = CloudflareHTTPTransport(
        httpx_transport=httpx.MockTransport(
            lambda request: pytest.fail("HTTP must not be called.")
        )
    )

    with pytest.raises(ProviderError):
        asyncio.run(
            transport.create_chat_completion(
                {
                    "model": CLOUDFLARE_MODELS[0],
                    "messages": [{"role": "user", "content": "Hello"}],
                },
                credentials,
            )
        )


def test_cloudflare_rejects_unapproved_model():
    transport = CloudflareHTTPTransport()
    with pytest.raises(ProviderError):
        asyncio.run(
            transport.create_chat_completion(
                {
                    "model": "unapproved-model",
                    "messages": [{"role": "user", "content": "Hello"}],
                },
                CREDENTIALS,
            )
        )


def test_cloudflare_transport_sends_authenticated_chat():
    captured = {}

    async def handler(request):
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "cf-offline-response",
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": "Cloudflare offline response",
                    }
                }],
            },
        )

    adapter = CloudflareProviderAdapter(
        httpx_transport=httpx.MockTransport(handler)
    )
    response = asyncio.run(
        adapter.send_authenticated(
            ProviderRequest("Hello", CLOUDFLARE_MODELS[0]),
            CREDENTIALS,
        )
    )

    assert response.provider == "cloudflare"
    assert response.content == "Cloudflare offline response"
    assert captured["url"] == (
        "https://api.cloudflare.com/client/v4/accounts/"
        + ACCOUNT_ID
        + "/ai/v1/chat/completions"
    )
    assert captured["headers"]["authorization"] == (
        "Bearer " + CREDENTIALS["api_token"]
    )
    assert captured["payload"]["model"] == CLOUDFLARE_MODELS[0]
    assert CREDENTIALS["api_token"] not in json.dumps(
        captured["payload"]
    )


def test_cloudflare_transport_rejects_http_error_without_body_leak():
    async def handler(request):
        return httpx.Response(
            401,
            text="secret provider diagnostic must not escape",
        )

    transport = CloudflareHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )

    with pytest.raises(ProviderHTTPError) as captured:
        asyncio.run(
            transport.create_chat_completion(
                {
                    "model": CLOUDFLARE_MODELS[0],
                    "messages": [{"role": "user", "content": "Hello"}],
                },
                CREDENTIALS,
            )
        )

    assert captured.value.status_code == 401
    assert "secret provider diagnostic" not in str(captured.value)


def test_cloudflare_native_streaming_assembles_text_and_usage():
    captured = {}
    chunks = []

    async def handler(request):
        captured["headers"] = dict(request.headers)
        captured["payload"] = json.loads(request.content)

        events = [
            {
                "id": "cf-stream-id",
                "choices": [{"delta": {"content": "Halo "}}],
            },
            {
                "id": "cf-stream-id",
                "choices": [{"delta": {"content": "CYHOEDDUSS"}}],
            },
            {
                "id": "cf-stream-id",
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

    adapter = CloudflareProviderAdapter(
        httpx_transport=httpx.MockTransport(handler)
    )

    response = asyncio.run(
        adapter.stream_authenticated(
            ProviderRequest("Hello", CLOUDFLARE_MODELS[1]),
            CREDENTIALS,
            chunks.append,
        )
    )

    assert response.content == "Halo CYHOEDDUSS"
    assert chunks == ["Halo ", "CYHOEDDUSS"]
    assert response.request_id == "cf-stream-id"
    assert response.usage.prompt_tokens == 7
    assert response.usage.completion_tokens == 3
    assert response.usage.total_tokens == 10
    assert captured["headers"]["accept"] == "text/event-stream"
    assert captured["payload"]["stream"] is True


def test_cloudflare_stream_rejects_incomplete_response():
    async def handler(request):
        event = {
            "choices": [{"delta": {"content": "Partial"}}]
        }
        return httpx.Response(
            200,
            text=f"data: {json.dumps(event)}\n\n",
        )

    transport = CloudflareHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )

    with pytest.raises(ProviderError, match="incomplete or empty stream"):
        asyncio.run(
            transport.stream_chat_completion(
                {
                    "model": CLOUDFLARE_MODELS[0],
                    "messages": [{"role": "user", "content": "Hello"}],
                },
                CREDENTIALS,
                lambda chunk: None,
            )
        )
