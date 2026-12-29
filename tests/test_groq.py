import asyncio
import json

import httpx
import pytest

from cyhoedduss.errors import ProviderError
from cyhoedduss.models import ProviderRequest
from cyhoedduss.providers.groq import (
    GroqCompatibility,
    GroqProviderAdapter,
)
from cyhoedduss.providers.transport import GroqHTTPTransport


def test_groq_merges_system_and_persona_into_single_system_message():
    request = ProviderRequest(
        message="Hello",
        model="test-model",
        system_instruction="System context",
        persona_instruction="Persona context",
    )

    messages = GroqCompatibility().encode_request(request)["messages"]

    assert messages == [
        {
            "role": "system",
            "content": (
                "[CYHOEDDUSS SYSTEM INSTRUCTION]\nSystem context\n\n"
                "[CYHOEDDUSS PERSONA INSTRUCTION]\nPersona context"
            ),
        },
        {"role": "user", "content": "Hello"},
    ]




def test_groq_omits_empty_optional_context():
    request = ProviderRequest("Hello", "test-model")
    payload = GroqCompatibility().encode_request(request)

    assert payload == {
        "model": "test-model",
        "messages": [{"role": "user", "content": "Hello"}],
    }


def test_groq_decodes_response():
    request = ProviderRequest("Hello", "test-model")
    response = GroqCompatibility().decode_response(
        {
            "id": "chatcmpl-test",
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": "Hello from Groq",
                }
            }],
        },
        request,
    )

    assert response.provider == "groq"
    assert response.model == "test-model"
    assert response.content == "Hello from Groq"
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
def test_groq_maps_valid_token_usage(usage, expected):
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

    response = GroqCompatibility().decode_response(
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


def test_groq_omits_missing_or_malformed_token_usage():
    request = ProviderRequest("Hello", "test-model")
    compatibility = GroqCompatibility()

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
def test_groq_rejects_invalid_response(payload):
    with pytest.raises(ProviderError):
        GroqCompatibility().decode_response(
            payload,
            ProviderRequest("Hello", "test-model"),
        )


def test_groq_adapter_requires_authentication():
    adapter = GroqProviderAdapter()
    assert adapter.provider_id == "groq"
    assert adapter.requires_credentials is True

    with pytest.raises(ProviderError):
        asyncio.run(adapter.send(ProviderRequest("Hello", "test-model")))


def test_groq_transport_uses_bearer_header_and_official_endpoint():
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

    transport = GroqHTTPTransport(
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
    assert observed["url"] == GroqHTTPTransport.BASE_URL
    assert observed["headers"]["authorization"] == "Bearer test-secret"
    assert "test-secret" not in json.dumps(observed["payload"])


def test_groq_transport_does_not_follow_redirects():
    observed = []

    async def handler(request):
        observed.append(str(request.url))
        return httpx.Response(
            302,
            headers={"location": "https://example.invalid/collect"},
        )

    transport = GroqHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )

    with pytest.raises(ProviderError):
        asyncio.run(
            transport.create_chat_completion(
                {"model": "test-model", "messages": []},
                "test-secret",
            )
        )

    assert observed == [GroqHTTPTransport.BASE_URL]


def test_groq_transport_rejects_oversized_response():
    async def handler(request):
        return httpx.Response(
            200,
            content=b'{"payload":"' + b"x" * 200 + b'"}',
        )

    transport = GroqHTTPTransport(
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


def test_groq_transport_sanitizes_http_errors():
    async def handler(request):
        return httpx.Response(401, text="test-secret invalid")

    transport = GroqHTTPTransport(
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


def test_groq_transport_rejects_invalid_model_and_credential():
    transport = GroqHTTPTransport(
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


def test_groq_core_adapter_sends_authenticated_request():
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
                        "content": "Groq adapter response",
                    }
                }],
            },
        )

    adapter = GroqProviderAdapter(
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
    assert response.content == "Groq adapter response"
    assert observed["authorization"] == "Bearer offline-secret"
    assert "offline-secret" not in repr(observed["body"])


def test_groq_native_streaming_assembles_text_and_usage():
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

    transport = GroqHTTPTransport(httpx_transport=httpx.MockTransport(handler))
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
def test_groq_native_streaming_rejects_credentials_with_newlines(credential):
    async def handler(request):
        raise AssertionError("HTTP request must not be sent")

    transport = GroqHTTPTransport(httpx_transport=httpx.MockTransport(handler))
    with pytest.raises(ProviderError, match="credentials are unavailable"):
        asyncio.run(
            transport.stream_chat_completion(
                {"model": "test-model", "messages": []},
                credential,
                lambda chunk: None,
            )
        )

def test_groq_native_streaming_rejects_incomplete_stream():
    async def handler(request):
        event = {"choices": [{"delta": {"content": "Partial"}}]}
        return httpx.Response(
            200,
            text=f"data: {json.dumps(event)}\n\n",
        )

    transport = GroqHTTPTransport(httpx_transport=httpx.MockTransport(handler))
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


def test_groq_web_search_defers_to_agent_loop_tools():
    request = ProviderRequest(
        "Find current information",
        "openai/gpt-oss-20b",
        web_search=True,
    )

    payload = GroqCompatibility().encode_request(request)

    assert "tools" not in payload
    assert "tool_choice" not in payload
    assert "stream" not in payload


def test_groq_normal_request_does_not_enable_browser_search():
    request = ProviderRequest("Hello", "test-model")
    payload = GroqCompatibility().encode_request(request)

    assert "tools" not in payload
    assert "tool_choice" not in payload
    assert "stream" not in payload


def test_groq_error_detail_parsed_beyond_2048_bytes():
    padding = "x" * 2500
    body = json.dumps({
        "debug_padding": padding,
        "error": {"message": "Rate limit reached after padding"},
    }).encode("utf-8")
    assert len(body) > 2048

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, content=body, headers={"content-type": "application/json"})

    transport = GroqHTTPTransport(httpx_transport=httpx.MockTransport(handler))
    payload = {"model": "test-model", "messages": [{"role": "user", "content": "Hello"}]}

    with pytest.raises(ProviderError) as exc_info:
        asyncio.run(transport.create_chat_completion(payload, "gsk_test_key"))

    assert "Rate limit reached after padding" in str(exc_info.value)
