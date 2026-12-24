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


def test_openrouter_keeps_system_persona_and_user_separate():
    request = ProviderRequest(
        message="Hello",
        model="openai/gpt-oss-120b",
        system_instruction="System text",
        persona_instruction="Persona text",
    )
    messages = OpenRouterCompatibility().encode_request(request)["messages"]

    assert messages == [
        {"role": "system", "content": "[CYHOEDDUSS SYSTEM INSTRUCTION]\nSystem text"},
        {"role": "system", "content": "[CYHOEDDUSS PERSONA INSTRUCTION]\nPersona text"},
        {"role": "user", "content": "Hello"},
    ]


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
def test_openrouter_maps_valid_token_usage(usage, expected):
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

    response = OpenRouterCompatibility().decode_response(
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


def test_openrouter_omits_missing_or_malformed_token_usage():
    request = ProviderRequest("Hello", "test-model")
    compatibility = OpenRouterCompatibility()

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
    assert "HTTP status 401" in str(error.value)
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


def test_openrouter_transport_uses_free_routing_for_free_models():
    observed = {}

    async def handler(request):
        observed["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "id": "gen-free",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Free response",
                        }
                    }
                ],
            },
        )

    transport = OpenRouterHTTPTransport(
        httpx_transport=httpx.MockTransport(handler)
    )
    payload = {
        "model": "meta/muse-ember-1.1:free",
        "messages": [{"role": "user", "content": "Hello"}],
        "provider": {
            "data_collection": "deny",
            "zdr": True,
        },
    }

    result = asyncio.run(
        transport.create_chat_completion(payload, "offline-secret")
    )

    assert result["choices"][0]["message"]["content"] == "Free response"
    assert observed["payload"]["provider"] == {
        "data_collection": "allow",
    }


def test_fetch_openrouter_rate_info_parses_free_daily_requests(monkeypatch):
    import io
    import urllib.request
    from cyhoedduss.providers import openrouter as or_mod

    or_mod._OPENROUTER_KEY_INFO_CACHE.clear()

    payload = {
        "data": {
            "limit": 10.0,
            "limit_remaining": 8.5,
            "limit_reset": "daily",
            "usage": 1.5,
            "usage_daily": 0.25,
            "is_free_tier": True,
            "rate_limit": {"requests": 20, "interval": "1m"},
            "free_model_daily_requests": {
                "used": 12,
                "limit": 50,
                "remaining": 38,
            },
        }
    }

    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    calls = {"n": 0}

    def _fake_urlopen(req, timeout=6.0):
        calls["n"] += 1
        return _FakeResp(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    info = or_mod.fetch_openrouter_rate_info("sk-or-test-free-daily", force_refresh=True)
    assert info is not None
    assert info["limit_reset"] == "daily"
    assert info["free_model_daily_requests"] == {
        "used": 12,
        "limit": 50,
        "remaining": 38,
    }
    info_cached = or_mod.fetch_openrouter_rate_info("sk-or-test-free-daily")
    assert info_cached == info
    assert calls["n"] == 1


def test_fetch_openrouter_rate_info_handles_missing_or_malformed_free_daily(monkeypatch):
    import io
    import urllib.request
    from cyhoedduss.providers import openrouter as or_mod

    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    cases = [
        {"data": {"is_free_tier": True}},
        {"data": {"is_free_tier": True, "free_model_daily_requests": {"used": True, "limit": 50}}},
        {"data": {"is_free_tier": True, "free_model_daily_requests": {"used": -1, "limit": 50}}},
        {"data": {"is_free_tier": True, "free_model_daily_requests": "invalid"}},
        {"data": {"is_free_tier": True, "rate_limit": {"requests": -1, "interval": "10s"}}},
    ]

    for idx, payload in enumerate(cases):
        or_mod._OPENROUTER_KEY_INFO_CACHE.clear()
        monkeypatch.setattr(
            urllib.request,
            "urlopen",
            lambda req, timeout=6.0, p=payload: _FakeResp(json.dumps(p).encode("utf-8")),
        )
        info = or_mod.fetch_openrouter_rate_info(f"sk-or-test-bad-{idx}", force_refresh=True)
        assert info is not None
        assert info["free_model_daily_requests"] is None
        assert info["limit_reset"] is None
        assert info["rate_limit"] is None

    or_mod._OPENROUTER_KEY_INFO_CACHE.clear()
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda req, timeout=6.0: _FakeResp(
            json.dumps(
                {
                    "data": {
                        "is_free_tier": True,
                        "free_model_daily_requests": {"used": 45, "limit": 50},
                    }
                }
            ).encode("utf-8")
        ),
    )
    info = or_mod.fetch_openrouter_rate_info("sk-or-test-calc", force_refresh=True)
    assert info["free_model_daily_requests"] == {"used": 45, "limit": 50, "remaining": 5}
