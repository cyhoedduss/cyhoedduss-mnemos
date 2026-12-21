import asyncio
import json

import httpx
import pytest

from cyhoedduss.errors import ProviderError
from cyhoedduss.models import ProviderRequest
from cyhoedduss.providers.zai import (
    ZaiCompatibility,
    ZaiProviderAdapter,
)
from cyhoedduss.providers.transport import ZaiHTTPTransport


def test_zai_uses_official_api_endpoint():
    assert ZaiHTTPTransport.BASE_URL == (
        "https://api.z.ai/api/paas/v4/chat/completions"
    )



def test_zai_maps_system_and_persona_as_separate_system_messages():
    request = ProviderRequest(
        message="Hello",
        model="test-model",
        system_instruction="System context",
        persona_instruction="Persona context",
    )

    messages = ZaiCompatibility().encode_request(request)["messages"]

    assert messages == [
        {
            "role": "system",
            "content": "[CYHOEDDUSS SYSTEM INSTRUCTION]\nSystem context",
        },
        {
            "role": "system",
            "content": "[CYHOEDDUSS PERSONA INSTRUCTION]\nPersona context",
        },
        {"role": "user", "content": "Hello"},
    ]




def test_zai_omits_empty_optional_context():
    request = ProviderRequest("Hello", "test-model")
    payload = ZaiCompatibility().encode_request(request)

    assert payload == {
        "model": "test-model",
        "messages": [{"role": "user", "content": "Hello"}],
        "max_tokens": 4096,
        "thinking": {"type": "disabled"},
    }


def test_zai_decodes_response():
    request = ProviderRequest("Hello", "test-model")
    response = ZaiCompatibility().decode_response(
        {
            "id": "chatcmpl-test",
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": "Hello from Z.ai",
                }
            }],
        },
        request,
    )

    assert response.provider == "zai"
    assert response.model == "test-model"
    assert response.content == "Hello from Z.ai"
    assert response.request_id == "chatcmpl-test"


@pytest.mark.parametrize(
    ("usage", "expected"),
    [
        (
            {
                "prompt_tokens": 28,
                "completion_tokens": 179,
                "total_tokens": 207,
                "completion_tokens_details": {"reasoning_tokens": 64},
            },
            (28, 179, 207, 64),
        ),
        (
            {
                "prompt_tokens": 12,
                "completion_tokens": -1,
                "total_tokens": True,
                "completion_tokens_details": {
                    "reasoning_tokens": "64",
                },
            },
            (12, None, None, None),
        ),
        (
            {
                "prompt_tokens": False,
                "completion_tokens": -3,
                "total_tokens": "10",
            },
            None,
        ),
    ],
)
def test_zai_maps_valid_token_usage(usage, expected):
    payload = {
        "id": "usage-test",
        "choices": [{
            "message": {
                "role": "assistant",
                "content": "Usage test response",
            }
        }],
        "usage": usage,
    }

    response = ZaiCompatibility().decode_response(
        payload,
        ProviderRequest("Hello", "test-model"),
    )

    if expected is None:
        assert response.usage is None
    else:
        assert response.usage is not None
        assert (
            response.usage.prompt_tokens,
            response.usage.completion_tokens,
            response.usage.total_tokens,
            response.usage.thoughts_tokens,
        ) == expected


def test_zai_omits_missing_or_malformed_token_usage():
    request = ProviderRequest("Hello", "test-model")
    compatibility = ZaiCompatibility()

    base = {
        "id": "usage-test",
        "choices": [{
            "message": {
                "role": "assistant",
                "content": "Usage test response",
            }
        }],
    }

    assert compatibility.decode_response(base, request).usage is None

    malformed = {
        **base,
        "usage": ["not", "an", "object"],
    }
    assert compatibility.decode_response(malformed, request).usage is None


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
def test_zai_rejects_invalid_response(payload):
    with pytest.raises(ProviderError):
        ZaiCompatibility().decode_response(
            payload,
            ProviderRequest("Hello", "test-model"),
        )


def test_zai_adapter_requires_authentication():
    adapter = ZaiProviderAdapter()
    assert adapter.provider_id == "zai"
    assert adapter.requires_credentials is True

    with pytest.raises(ProviderError):
        asyncio.run(adapter.send(ProviderRequest("Hello", "test-model")))


def test_zai_transport_uses_bearer_header_and_official_endpoint():
    observed = {}

    async def handler(request):
        observed["url"] = str(request.url)
        observed["headers"] = dict(request.headers)
        observed["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": "Offline response",
                    }
                }],
            },
        )

    transport = ZaiHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )
    payload = {
        "model": "test-model",
        "messages": [{"role": "user", "content": "Hello"}],
    }

    result = asyncio.run(
        transport.create_chat_completion(payload, "test-secret")
    )

    assert result["choices"][0]["message"]["content"] == "Offline response"
    assert observed["url"] == ZaiHTTPTransport.BASE_URL
    assert observed["headers"]["authorization"] == "Bearer test-secret"
    assert "test-secret" not in json.dumps(observed["payload"])


def test_zai_transport_does_not_follow_redirects():
    observed = []

    async def handler(request):
        observed.append(str(request.url))
        return httpx.Response(
            302,
            headers={"location": "https://example.invalid/collect"},
        )

    transport = ZaiHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )

    with pytest.raises(ProviderError):
        asyncio.run(
            transport.create_chat_completion(
                {"model": "test-model", "messages": []},
                "test-secret",
            )
        )

    assert observed == [ZaiHTTPTransport.BASE_URL]


def test_zai_transport_rejects_oversized_response():
    async def handler(request):
        return httpx.Response(
            200,
            content=b'{"payload":"' + b"x" * 200 + b'"}',
        )

    transport = ZaiHTTPTransport(
        max_response_bytes=64,
        httpx_transport=httpx.MockTransport(handler),
    )

    with pytest.raises(ProviderError, match="size limit"):
        asyncio.run(
            transport.create_chat_completion(
                {"model": "test-model", "messages": []},
                "test-secret",
            )
        )


def test_zai_transport_sanitizes_http_errors():
    async def handler(request):
        return httpx.Response(401, text="test-secret invalid")

    transport = ZaiHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )

    with pytest.raises(ProviderError) as error:
        asyncio.run(
            transport.create_chat_completion(
                {"model": "test-model", "messages": []},
                "test-secret",
            )
        )

    assert "test-secret" not in str(error.value)


def test_zai_transport_rejects_invalid_model_and_credential():
    transport = ZaiHTTPTransport(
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
                "bad\nkey",
            )

    asyncio.run(run())


def test_zai_core_adapter_sends_authenticated_request():
    observed = {}

    async def handler(request):
        observed["authorization"] = request.headers["authorization"]
        observed["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-core",
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": "Z.ai adapter response",
                    }
                }],
            },
        )

    adapter = ZaiProviderAdapter(
        httpx_transport=httpx.MockTransport(handler)
    )

    from cyhoedduss.models import ProviderResponse

    response = asyncio.run(
        adapter.send_authenticated(
            ProviderRequest("Hello", "test-model"),
            "offline-secret",
        )
    )

    assert isinstance(response, ProviderResponse)
    assert response.content == "Z.ai adapter response"
    assert observed["authorization"] == "Bearer offline-secret"
    assert "offline-secret" not in repr(observed["body"])


def test_zai_native_streaming_assembles_text_and_usage():
    observed = {}
    events = [
        {"id": "chatcmpl-stream", "choices": [{"delta": {"content": "Halo "}}]},
        {"id": "chatcmpl-stream", "choices": [{"delta": {"content": "CYHOEDDUSS"}}]},
        {
            "id": "chatcmpl-stream",
            "choices": [],
            "usage": {"prompt_tokens": 8, "completion_tokens": 4, "total_tokens": 12},
        },
    ]

    async def handler(request):
        observed["headers"] = dict(request.headers)
        observed["payload"] = json.loads(request.content)
        body = "".join(f"data: {json.dumps(event)}\n\n" for event in events)
        return httpx.Response(200, text=body + "data: [DONE]\n\n")

    transport = ZaiHTTPTransport(httpx_transport=httpx.MockTransport(handler))
    chunks = []
    result = asyncio.run(
        transport.stream_chat_completion(
            {"model": "test-model", "messages": []},
            "test-secret",
            chunks.append,
        )
    )

    assert chunks == ["Halo ", "CYHOEDDUSS"]
    assert result["choices"][0]["message"]["content"] == "Halo CYHOEDDUSS"
    assert result["id"] == "chatcmpl-stream"
    assert result["usage"]["total_tokens"] == 12
    assert observed["headers"]["accept"] == "text/event-stream"
    assert observed["payload"]["stream"] is True
    assert observed["payload"]["stream_options"] == {"include_usage": True}
    assert "test-secret" not in json.dumps(observed["payload"])



@pytest.mark.parametrize("credential", ["bad\rkey", "bad\nkey"])
def test_zai_native_streaming_rejects_credentials_with_newlines(credential):
    async def handler(request):
        raise AssertionError("HTTP request must not be sent")

    transport = ZaiHTTPTransport(httpx_transport=httpx.MockTransport(handler))
    with pytest.raises(ProviderError, match="credentials are unavailable"):
        asyncio.run(
            transport.stream_chat_completion(
                {"model": "test-model", "messages": []},
                credential,
                lambda chunk: None,
            )
        )

def test_zai_native_streaming_rejects_incomplete_stream():
    async def handler(request):
        event = {"choices": [{"delta": {"content": "Partial"}}]}
        return httpx.Response(
            200,
            text=f"data: {json.dumps(event)}\n\n",
        )

    transport = ZaiHTTPTransport(httpx_transport=httpx.MockTransport(handler))
    chunks = []
    with pytest.raises(ProviderError, match="incomplete or empty stream"):
        asyncio.run(
            transport.stream_chat_completion(
                {"model": "test-model", "messages": []},
                "test-secret",
                chunks.append,
            )
        )
    assert chunks == ["Partial"]
