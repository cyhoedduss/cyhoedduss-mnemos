import asyncio
import json

import httpx
import pytest

from cyhoedduss.errors import ProviderError, ProviderHTTPError
from cyhoedduss.models import ProviderRequest
from cyhoedduss.providers.gemini import (
    GeminiCompatibility,
    GeminiProviderAdapter,
)
from cyhoedduss.providers.transport import GeminiHTTPTransport


def test_gemini_maps_system_and_persona_as_separate_parts():
    request = ProviderRequest(
        message="Hello",
        model="gemini-test",
        system_instruction="System context",
        persona_instruction="Persona context",
    )

    payload = GeminiCompatibility().encode_request(request)

    assert payload["systemInstruction"]["parts"] == [
        {"text": "[CYHOEDDUSS SYSTEM INSTRUCTION]\nSystem context"},
        {"text": "[CYHOEDDUSS PERSONA INSTRUCTION]\nPersona context"},
    ]
    assert payload["contents"][-1] == {
        "role": "user",
        "parts": [{"text": "Hello"}],
    }




def test_gemini_omits_empty_optional_context():
    request = ProviderRequest("Hello", "gemini-test")
    payload = GeminiCompatibility().encode_request(request)

    assert "systemInstruction" not in payload
    assert len(payload["contents"]) == 1


def test_gemini_decodes_response():
    request = ProviderRequest("Hello", "gemini-test")
    payload = {
        "responseId": "response-123",
        "usageMetadata": {
            "promptTokenCount": 21,
            "candidatesTokenCount": 14,
            "totalTokenCount": 35,
            "thoughtsTokenCount": 3,
        },
        "candidates": [{
            "content": {
                "role": "model",
                "parts": [{"text": "Hello "}, {"text": "from Gemini"}],
            }
        }],
    }

    response = GeminiCompatibility().decode_response(payload, request)

    assert response.provider == "gemini"
    assert response.model == "gemini-test"
    assert response.content == "Hello from Gemini"
    assert response.request_id == "response-123"
    assert response.usage.prompt_tokens == 21
    assert response.usage.completion_tokens == 14
    assert response.usage.total_tokens == 35
    assert response.usage.thoughts_tokens == 3


def test_gemini_ignores_invalid_usage_metadata():
    request = ProviderRequest("Hello", "gemini-test")
    payload = {
        "usageMetadata": {
            "promptTokenCount": True,
            "candidatesTokenCount": -2,
            "totalTokenCount": "unknown",
        },
        "candidates": [{
            "content": {"parts": [{"text": "Still works"}]}
        }],
    }
    response = GeminiCompatibility().decode_response(payload, request)
    assert response.content == "Still works"
    assert response.usage is None


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"candidates": []},
        {"candidates": [{}]},
        {"candidates": [{"content": {"parts": "invalid"}}]},
        {"candidates": [{"content": {"parts": [{"text": 123}]}}]},
        {"candidates": [{"content": {"parts": []}}]},
    ],
)
def test_gemini_rejects_invalid_response(payload):
    request = ProviderRequest("Hello", "gemini-test")
    with pytest.raises(ProviderError):
        GeminiCompatibility().decode_response(payload, request)


def test_gemini_probe_uses_authenticated_adapter_and_small_output():
    observed = {}

    async def handler(request):
        observed["headers"] = dict(request.headers)
        observed["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "candidates": [{
                    "content": {"parts": [{"text": "OK"}]}
                }]
            },
        )

    adapter = GeminiProviderAdapter(
        httpx_transport=httpx.MockTransport(handler)
    )

    response = asyncio.run(
        adapter.probe_authenticated(
            ProviderRequest("Reply with OK.", "gemini-test"),
            "test-secret",
        )
    )

    assert response.content == "OK"
    assert response.provider == "gemini"
    assert response.model == "gemini-test"
    assert observed["headers"]["x-goog-api-key"] == "test-secret"
    assert observed["payload"]["generationConfig"]["maxOutputTokens"] == 64


def test_gemini_probe_preserves_http_status():
    async def handler(request):
        return httpx.Response(404, text="model unavailable")

    adapter = GeminiProviderAdapter(
        httpx_transport=httpx.MockTransport(handler)
    )

    with pytest.raises(ProviderHTTPError) as error:
        asyncio.run(
            adapter.probe_authenticated(
                ProviderRequest("Reply with OK.", "gemini-missing"),
                "test-secret",
            )
        )

    assert error.value.status_code == 404


def test_gemini_adapter_requires_authentication():
    adapter = GeminiProviderAdapter()
    assert adapter.provider_id == "gemini"
    assert adapter.requires_credentials is True

    with pytest.raises(ProviderError):
        asyncio.run(adapter.send(ProviderRequest("Hello", "gemini-test")))


def test_gemini_transport_uses_api_key_header_and_native_endpoint():
    observed = {}

    async def handler(request):
        observed["url"] = str(request.url)
        observed["headers"] = dict(request.headers)
        observed["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "candidates": [{
                    "content": {
                        "parts": [{"text": "Hello"}],
                    }
                }]
            },
        )

    transport = GeminiHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )

    async def run():
        return await transport.generate_content(
            "gemini-test",
            {"contents": [{"role": "user", "parts": [{"text": "Hello"}]}]},
            "test-secret",
        )

    result = asyncio.run(run())

    assert result["candidates"][0]["content"]["parts"][0]["text"] == "Hello"
    assert observed["url"].endswith(
        "/v1beta/models/gemini-test:generateContent"
    )
    assert observed["headers"]["x-goog-api-key"] == "test-secret"
    assert "test-secret" not in json.dumps(observed["payload"])
    assert observed["payload"]["contents"][0]["parts"][0]["text"] == "Hello"


def test_gemini_transport_lists_models_with_authenticated_pagination():
    observed = []

    async def handler(request):
        observed.append(request)
        if request.url.params.get("pageToken") == "next-page":
            return httpx.Response(200, json={
                "models": [{
                    "name": "models/gemini-second",
                    "supportedGenerationMethods": ["generateContent"],
                }]
            })
        return httpx.Response(200, json={
            "models": [{
                "name": "models/gemini-first",
                "supportedGenerationMethods": ["generateContent"],
            }],
            "nextPageToken": "next-page",
        })

    transport = GeminiHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )
    result = asyncio.run(transport.list_models("test-secret"))

    assert [item["name"] for item in result["models"]] == [
        "models/gemini-first",
        "models/gemini-second",
    ]
    assert len(observed) == 2
    assert all(
        request.headers["x-goog-api-key"] == "test-secret"
        for request in observed
    )
    assert all(request.method == "GET" for request in observed)
    assert all("test-secret" not in str(request.url) for request in observed)
    assert observed[0].url.params["pageSize"] == "1000"
    assert observed[1].url.params["pageToken"] == "next-page"


def test_gemini_transport_sanitizes_model_catalogue_errors():
    async def handler(request):
        return httpx.Response(403, text="test-secret denied")

    transport = GeminiHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )
    with pytest.raises(ProviderError) as error:
        asyncio.run(transport.list_models("test-secret"))
    assert "test-secret" not in str(error.value)


def test_gemini_transport_does_not_follow_redirects():
    observed = []

    async def handler(request):
        observed.append(str(request.url))
        return httpx.Response(
            302,
            headers={"location": "https://example.invalid/collect"},
        )

    transport = GeminiHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )

    with pytest.raises(ProviderError):
        asyncio.run(
            transport.generate_content("gemini-test", {}, "test-secret")
        )

    assert len(observed) == 1
    assert "example.invalid" not in observed[0]


def test_gemini_transport_rejects_oversized_response():
    async def handler(request):
        return httpx.Response(
            200,
            content=b'{"payload":"' + b"x" * 200 + b'"}',
        )

    transport = GeminiHTTPTransport(
        max_response_bytes=64,
        httpx_transport=httpx.MockTransport(handler),
    )

    with pytest.raises(ProviderError, match="size limit"):
        asyncio.run(
            transport.generate_content("gemini-test", {}, "test-secret")
        )


def test_gemini_transport_sanitizes_http_errors():
    async def handler(request):
        return httpx.Response(401, text="test-secret invalid")

    transport = GeminiHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )

    with pytest.raises(ProviderError) as error:
        asyncio.run(
            transport.generate_content("gemini-test", {}, "test-secret")
        )

    assert "test-secret" not in str(error.value)


def test_gemini_transport_rejects_invalid_models_and_credentials():
    transport = GeminiHTTPTransport(
        httpx_transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={})
        )
    )

    async def run():
        with pytest.raises(ProviderError):
            await transport.generate_content("../invalid", {}, "secret")
        with pytest.raises(ProviderError):
            await transport.generate_content("gemini-test", {}, "bad\nkey")
        with pytest.raises(ProviderError):
            await transport.list_models("bad\nkey")
        with pytest.raises(ProviderError):
            await transport.list_models("bad\rkey")

    asyncio.run(run())


def test_gemini_adapter_preserves_model_for_concurrent_requests():
    observed = []

    async def handler(request):
        model = request.url.path.split("/")[-1].split(":")[0]
        observed.append(model)
        await asyncio.sleep(0)
        return httpx.Response(
            200,
            json={
                "responseId": model,
                "candidates": [{
                    "content": {"parts": [{"text": model}]}
                }],
            },
        )

    adapter = GeminiProviderAdapter(
        httpx_transport=httpx.MockTransport(handler)
    )

    async def run():
        first, second = await asyncio.gather(
            adapter.send_authenticated(
                ProviderRequest("One", "gemini-one"), "secret-one"
            ),
            adapter.send_authenticated(
                ProviderRequest("Two", "gemini-two"), "secret-two"
            ),
        )
        return first, second

    first, second = asyncio.run(run())

    assert first.model == "gemini-one"
    assert first.content == "gemini-one"
    assert second.model == "gemini-two"
    assert second.content == "gemini-two"
    assert sorted(observed) == ["gemini-one", "gemini-two"]


def test_gemini_native_streaming_assembles_text_and_usage():
    events = [
        {
            "responseId": "gemini-stream-1",
            "candidates": [{
                "content": {"parts": [{"text": "Halo "}]}
            }],
        },
        {
            "responseId": "gemini-stream-1",
            "candidates": [{
                "content": {"parts": [{"text": "CYHOEDDUSS"}]},
                "finishReason": "STOP",
            }],
            "usageMetadata": {
                "promptTokenCount": 8,
                "candidatesTokenCount": 4,
                "totalTokenCount": 12,
            },
        },
    ]

    async def handler(request):
        assert request.url.path.endswith(
            "/v1beta/models/gemini-test:streamGenerateContent"
        )
        assert request.url.params["alt"] == "sse"
        assert request.headers["accept"] == "text/event-stream"
        body = "".join(
            f"data: {json.dumps(event)}\n\n" for event in events
        )
        return httpx.Response(200, text=body)

    adapter = GeminiProviderAdapter(
        httpx_transport=httpx.MockTransport(handler)
    )
    chunks = []

    response = asyncio.run(
        adapter.stream_authenticated(
            ProviderRequest("Hello", "gemini-test"),
            "test-secret",
            chunks.append,
        )
    )

    assert chunks == ["Halo ", "CYHOEDDUSS"]
    assert response.content == "Halo CYHOEDDUSS"
    assert response.request_id == "gemini-stream-1"
    assert response.usage.prompt_tokens == 8
    assert response.usage.completion_tokens == 4
    assert response.usage.total_tokens == 12



@pytest.mark.parametrize("credential", ["bad\rkey", "bad\nkey"])
def test_gemini_native_streaming_rejects_credentials_with_newlines(credential):
    async def handler(request):
        raise AssertionError("HTTP request must not be sent")

    transport = GeminiHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )
    with pytest.raises(ProviderError, match="credentials are unavailable"):
        asyncio.run(
            transport.stream_generate_content(
                "gemini-test", {"contents": []}, credential, lambda chunk: None
            )
        )

def test_gemini_native_streaming_rejects_incomplete_stream():
    event = {
        "candidates": [{
            "content": {"parts": [{"text": "Partial"}]}
        }]
    }

    async def handler(request):
        return httpx.Response(
            200,
            text=f"data: {json.dumps(event)}\n\n",
        )

    transport = GeminiHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )
    chunks = []

    with pytest.raises(ProviderError, match="before completion"):
        asyncio.run(
            transport.stream_generate_content(
                "gemini-test",
                {"contents": []},
                "test-secret",
                chunks.append,
            )
        )

    assert chunks == ["Partial"]

@pytest.mark.parametrize(
    "finish_reason",
    ["MAX_TOKENS", "SAFETY", "RECITATION", "BLOCKLIST", "OTHER",
     "FINISH_REASON_UNSPECIFIED"],
)
def test_gemini_native_streaming_rejects_non_stop_finish_reasons(finish_reason):
    event = {
        "candidates": [{
            "content": {"parts": [{"text": "Partial"}]},
            "finishReason": finish_reason,
        }]
    }

    async def handler(request):
        return httpx.Response(
            200,
            text=f"data: {json.dumps(event)}\n\n",
        )

    transport = GeminiHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )
    chunks = []

    with pytest.raises(ProviderError, match="did not complete normally"):
        asyncio.run(
            transport.stream_generate_content(
                "gemini-test",
                {"contents": []},
                "test-secret",
                chunks.append,
            )
        )

    assert chunks == ["Partial"]


def test_gemini_web_search_encodes_google_search_tool():
    request = ProviderRequest(
        "Find current information",
        "gemini-test",
        web_search=True,
    )

    payload = GeminiCompatibility().encode_request(request)

    assert payload["tools"] == [{"googleSearch": {}}]


def test_gemini_normal_request_does_not_enable_search():
    request = ProviderRequest("Hello", "gemini-test")
    payload = GeminiCompatibility().encode_request(request)

    assert "tools" not in payload


def test_gemini_extracts_safe_grounding_sources():
    request = ProviderRequest(
        "Find current information",
        "gemini-test",
        web_search=True,
    )
    payload = {
        "candidates": [{
            "content": {"parts": [{"text": "Search result"}]},
            "groundingMetadata": {
                "groundingChunks": [
                    {
                        "web": {
                            "title": "Official Documentation",
                            "uri": "https://example.com/docs",
                        }
                    },
                    {
                        "web": {
                            "title": "Unsafe URL",
                            "uri": "javascript:alert(1)",
                        }
                    },
                    {
                        "web": {
                            "title": "Duplicate",
                            "uri": "https://example.com/docs",
                        }
                    },
                ]
            },
        }]
    }

    response = GeminiCompatibility().decode_response(payload, request)

    assert response.content == "Search result"
    assert response.sources == (
        ("Official Documentation", "https://example.com/docs"),
    )


def test_gemini_web_search_without_grounding_metadata_has_no_sources():
    request = ProviderRequest(
        "Find current information",
        "gemini-test",
        web_search=True,
    )
    payload = {
        "candidates": [{
            "content": {"parts": [{"text": "Answer without sources"}]},
        }]
    }

    response = GeminiCompatibility().decode_response(payload, request)

    assert response.content == "Answer without sources"
    assert response.sources == ()

def test_gemini_adapter_preserves_sanitized_http_diagnostic():
    async def handler(request):
        return httpx.Response(
            429,
            json={
                "error": {
                    "status": "RESOURCE_EXHAUSTED",
                    "message": "Private diagnostic containing test-secret",
                }
            },
        )

    adapter = GeminiProviderAdapter(
        httpx_transport=httpx.MockTransport(handler)
    )

    with pytest.raises(ProviderHTTPError) as captured:
        asyncio.run(
            adapter.send_authenticated(
                ProviderRequest("Test request", "gemini-test"),
                "test-secret",
            )
        )

    message = str(captured.value)
    assert captured.value.status_code == 429
    assert "HTTP 429" in message
    assert "RESOURCE_EXHAUSTED" in message
    assert "test-secret" not in message
    assert "Private diagnostic" not in message


def test_gemini_adapter_keeps_http_status_when_error_body_is_invalid():
    async def handler(request):
        return httpx.Response(403, content=b"not-json test-secret")

    adapter = GeminiProviderAdapter(
        httpx_transport=httpx.MockTransport(handler)
    )

    with pytest.raises(ProviderHTTPError) as captured:
        asyncio.run(
            adapter.send_authenticated(
                ProviderRequest("Test request", "gemini-test"),
                "test-secret",
            )
        )

    assert captured.value.status_code == 403
    assert "HTTP 403" in str(captured.value)
    assert "test-secret" not in str(captured.value)


def test_gemini_decodes_function_call_id_and_thought_signature_parallel():
    request = ProviderRequest("Cek cuaca dan waktu", "gemini-helium")
    payload = {
        "candidates": [{
            "content": {
                "role": "model",
                "parts": [
                    {
                        "functionCall": {
                            "id": "call_1",
                            "name": "get_time",
                            "args": {},
                        },
                        "thoughtSignature": "sig_first_part",
                    },
                    {
                        "functionCall": {
                            "id": "call_2",
                            "name": "get_weather",
                            "args": {"city": "Jakarta"},
                        }
                    },
                ],
            }
        }]
    }

    response = GeminiCompatibility().decode_response(payload, request)

    assert len(response.tool_calls) == 2
    assert response.tool_calls[0].name == "get_time"
    assert response.tool_calls[0].call_id == "call_1"
    assert response.tool_calls[0].thought_signature == "sig_first_part"
    assert response.tool_calls[1].name == "get_weather"
    assert response.tool_calls[1].call_id == "call_2"
    assert response.tool_calls[1].thought_signature is None


def test_gemini_encodes_tool_history_replaying_thought_signatures_in_order():
    request = ProviderRequest(
        message="Cek cuaca dan waktu",
        model="gemini-helium",
        tool_history=(
            {
                "calls": (
                    {
                        "name": "get_time",
                        "arguments": {},
                        "call_id": "call_1",
                        "thought_signature": "sig_first_part",
                    },
                    {
                        "name": "get_weather",
                        "arguments": {"city": "Jakarta"},
                        "call_id": "call_2",
                        "thought_signature": None,
                    },
                ),
                "results": (
                    {"name": "get_time", "call_id": "call_1", "output": "10:50 WIB"},
                    {"name": "get_weather", "call_id": "call_2", "output": "Cerah"},
                ),
            },
        ),
    )

    payload = GeminiCompatibility().encode_request(request)

    assert payload["contents"] == [
        {"role": "user", "parts": [{"text": "Cek cuaca dan waktu"}]},
        {
            "role": "model",
            "parts": [
                {
                    "functionCall": {"name": "get_time", "args": {}, "id": "call_1"},
                    "thoughtSignature": "sig_first_part",
                },
                {
                    "functionCall": {
                        "name": "get_weather",
                        "args": {"city": "Jakarta"},
                        "id": "call_2",
                    },
                },
            ],
        },
        {
            "role": "user",
            "parts": [
                {
                    "functionResponse": {
                        "name": "get_time",
                        "response": {"output": "10:50 WIB"},
                        "id": "call_1",
                    }
                },
                {
                    "functionResponse": {
                        "name": "get_weather",
                        "response": {"output": "Cerah"},
                        "id": "call_2",
                    }
                },
            ],
        },
    ]


def test_gemini_decode_filters_thought_parts_and_reports_finish_reason():
    from cyhoedduss.providers.gemini import GeminiCompatibility

    compat = GeminiCompatibility()
    req = ProviderRequest(message="Hi", model="gemini-4-hydrogen")
    resp = compat.decode_response(
        {
            "candidates": [{
                "finishReason": "STOP",
                "content": {
                    "parts": [
                        {"text": "internal reasoning", "thought": True},
                        {"text": "Final answer"},
                    ]
                },
            }]
        },
        req,
    )
    assert resp.content == "Final answer"

    with pytest.raises(ProviderError, match="SAFETY"):
        compat.decode_response(
            {
                "candidates": [{
                    "finishReason": "SAFETY",
                    "content": {"parts": []},
                }]
            },
            req,
        )


def test_gemini_stream_preserves_grounding_filters_thought_and_raises_http_error():
    from cyhoedduss.errors import ProviderHTTPError

    sse = "".join([
        'data: {"responseId": "r1", "candidates": [{"content": {"parts": [{"text": "secret thought", "thought": true}]}}]}\n\n',
        'data: {"candidates": [{"content": {"parts": [{"text": "Halo "}]}}]}\n\n',
        'data: {"candidates": [{"finishReason": "STOP", "groundingMetadata": {"groundingChunks": [{"web": {"uri": "https://example.com", "title": "Example"}}]}, "content": {"parts": [{"text": "Partner!"}]}}]}\n\n',
    ])

    def ok_handler(request):
        return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})

    adapter = GeminiProviderAdapter(httpx_transport=httpx.MockTransport(ok_handler))
    assert adapter.transport.timeout == 90.0
    chunks = []
    resp = asyncio.run(
        adapter.stream_authenticated(
            ProviderRequest(message="Hi", model="gemini-4-hydrogen", web_search=True),
            "fake-key",
            chunks.append,
        )
    )
    assert resp.content == "Halo Partner!"
    assert "".join(chunks) == "Halo Partner!"
    assert resp.sources == (("Example", "https://example.com"),)

    def err_handler(request):
        return httpx.Response(
            429,
            json={"error": {"status": "RESOURCE_EXHAUSTED"}},
        )

    adapter_err = GeminiProviderAdapter(httpx_transport=httpx.MockTransport(err_handler))
    with pytest.raises(ProviderHTTPError) as exc_info:
        asyncio.run(
            adapter_err.stream_authenticated(
                ProviderRequest(message="Hi", model="gemini-4-hydrogen"),
                "fake-key",
                lambda _: None,
            )
        )
    assert exc_info.value.status_code == 429
    assert "RESOURCE_EXHAUSTED" in str(exc_info.value)
