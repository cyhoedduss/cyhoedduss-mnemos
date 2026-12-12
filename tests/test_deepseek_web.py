import asyncio
import base64
import json

import httpx
import pytest

from cyhoedduss.errors import ProviderError
from cyhoedduss.models import ProviderRequest
from cyhoedduss.providers.deepseek_web import DeepSeekWebProviderAdapter


def make_request(**kwargs):
    values = {
        "message": "Hello DeepSeek",
        "model": "deepseek-web",
        "conversation_id": "test-conversation",
        "web_search": True,
    }
    values.update(kwargs)
    return ProviderRequest(**values)


def challenge_response():
    return {
        "code": 0,
        "data": {
            "biz_data": {
                "challenge": {
                    "algorithm": "DeepSeekHashV1",
                    "challenge": "challenge-value",
                    "salt": "salt-value",
                    "expire_at": 123456,
                    "difficulty": 150000,
                    "signature": "signature-value",
                    "target_path": "/api/v0/chat/completion",
                }
            }
        },
    }


def session_response():
    return {
        "code": 0,
        "data": {
            "biz_data": {
                "chat_session": {"id": "session-123"}
            }
        },
    }


def sse_response():
    events = [
        {
            "response_message_id": "message-123",
            "p": "response/fragments/0/content",
            "v": "Hello ",
        },
        {
            "p": "response/fragments/1/content",
            "v": "DeepSeek",
        },
    ]
    return "".join(
        "data: " + json.dumps(event) + "\n\n"
        for event in events
    ) + "data: [DONE]\n\n"


def make_transport():
    calls = []

    def handler(request):
        calls.append(request)

        if request.url.path == "/api/v0/chat_session/create":
            return httpx.Response(200, json=session_response())

        if request.url.path == "/api/v0/chat/create_pow_challenge":
            return httpx.Response(200, json=challenge_response())

        if request.url.path == "/api/v0/chat/completion":
            return httpx.Response(
                200,
                text=sse_response(),
                headers={"content-type": "text/event-stream"},
            )

        return httpx.Response(404)

    return httpx.MockTransport(handler), calls


def test_adapter_uses_direct_http_and_streams_without_tgpt(monkeypatch):
    transport, calls = make_transport()
    adapter = DeepSeekWebProviderAdapter(httpx_transport=transport)

    async def fake_pow(challenge):
        assert challenge["algorithm"] == "DeepSeekHashV1"
        return 42

    monkeypatch.setattr(adapter, "_solve_pow", fake_pow)

    response = asyncio.run(
        adapter.send_authenticated(make_request(), "fake-token")
    )

    assert response.content == "Hello DeepSeek"
    assert response.provider == "deepseek_web"
    assert len(calls) == 3

    completion = calls[-1]
    assert completion.url.path == "/api/v0/chat/completion"
    completion_body = json.loads(completion.content)
    assert completion_body["search_enabled"] is False
    assert completion_body["thinking_enabled"] is False
    assert completion.headers["authorization"] == "Bearer fake-token"
    assert completion.headers["x-ds-pow-response"]

    decoded = json.loads(
        base64.b64decode(
            completion.headers["x-ds-pow-response"]
        )
    )
    assert decoded["answer"] == 42


def test_stream_authenticated_emits_chunks(monkeypatch):
    transport, _ = make_transport()
    adapter = DeepSeekWebProviderAdapter(httpx_transport=transport)

    async def fake_pow(challenge):
        return 42

    monkeypatch.setattr(adapter, "_solve_pow", fake_pow)

    chunks = []
    response = asyncio.run(
        adapter.stream_authenticated(
            make_request(), "fake-token", chunks.append
        )
    )

    assert response.content == "Hello DeepSeek"
    assert "".join(chunks) == response.content


def test_session_is_reused_for_same_conversation(monkeypatch):
    transport, calls = make_transport()
    adapter = DeepSeekWebProviderAdapter(httpx_transport=transport)

    async def fake_pow(challenge):
        return 42

    monkeypatch.setattr(adapter, "_solve_pow", fake_pow)

    async def run():
        await adapter.send_authenticated(make_request(), "token")
        await adapter.send_authenticated(make_request(), "token")

    asyncio.run(run())

    session_calls = [
        call for call in calls
        if call.url.path == "/api/v0/chat_session/create"
    ]
    assert len(session_calls) == 1

    completion_calls = [
        call for call in calls
        if call.url.path == "/api/v0/chat/completion"
    ]
    second_body = json.loads(completion_calls[1].content)
    assert second_body["parent_message_id"] == "message-123"


def test_adapter_rejects_invalid_token():
    adapter = DeepSeekWebProviderAdapter()

    with pytest.raises(ProviderError):
        asyncio.run(
            adapter.send_authenticated(
                make_request(), "bad\r\ntoken"
            )
        )


def test_unauthenticated_send_is_rejected():
    adapter = DeepSeekWebProviderAdapter()

    with pytest.raises(ProviderError):
        asyncio.run(adapter.send(make_request()))


def test_session_parser_supports_current_response_shape():
    assert DeepSeekWebProviderAdapter._session_id(
        session_response()
    ) == "session-123"


def test_sse_parser_supports_fragment_content():
    event = {
        "p": "response/fragments",
        "v": [
            {"content": "one"},
            {"content": "two"},
        ],
    }
    assert DeepSeekWebProviderAdapter._event_text(event) == "onetwo"


def test_sse_parser_supports_choices_delta():
    event = {
        "choices": [
            {"delta": {"content": "hello"}}
        ]
    }
    assert DeepSeekWebProviderAdapter._event_text(event) == "hello"


def test_native_search_and_thinking_default_off(monkeypatch):
    transport, calls = make_transport()
    adapter = DeepSeekWebProviderAdapter(httpx_transport=transport)

    async def fake_pow(challenge):
        return 42

    monkeypatch.setattr(adapter, "_solve_pow", fake_pow)

    asyncio.run(
        adapter.send_authenticated(
            make_request(web_search=False),
            "fake-token",
        )
    )

    completion = next(
        call for call in calls
        if call.url.path == "/api/v0/chat/completion"
    )
    body = json.loads(completion.content)

    assert body["search_enabled"] is False
    assert body["thinking_enabled"] is False


@pytest.mark.parametrize(
    ("search_enabled", "thinking_enabled"),
    [
        (True, False),
        (False, True),
        (True, True),
    ],
)
def test_native_search_and_thinking_follow_adapter_settings(
    monkeypatch, search_enabled, thinking_enabled
):
    transport, calls = make_transport()
    adapter = DeepSeekWebProviderAdapter(httpx_transport=transport)
    adapter.search_enabled = search_enabled
    adapter.thinking_enabled = thinking_enabled

    async def fake_pow(challenge):
        return 42

    monkeypatch.setattr(adapter, "_solve_pow", fake_pow)

    asyncio.run(
        adapter.send_authenticated(make_request(), "fake-token")
    )

    completion = next(
        call for call in calls
        if call.url.path == "/api/v0/chat/completion"
    )
    body = json.loads(completion.content)

    assert body["search_enabled"] is search_enabled
    assert body["thinking_enabled"] is thinking_enabled
