"""Tests for the native httpx PowerBrainProviderAdapter (without tgpt)."""

import asyncio
import json

import httpx
import pytest

from cyhoedduss.errors import ProviderError, ProviderHTTPError
from cyhoedduss.models import ProviderRequest
from cyhoedduss.providers.powerbrain import PowerBrainProviderAdapter


def test_powerbrain_sends_native_json_payload_and_headers():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["user_agent"] = request.headers.get("user-agent")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(200, json={"data": "  Halo dari PowerBrain!  "})

    adapter = PowerBrainProviderAdapter(httpx_transport=httpx.MockTransport(handler))
    req = ProviderRequest(
        message="Halo",
        model="gpt-5",
        system_instruction="Jadilah ringkas.",
        persona_instruction="Gunakan gaya ramah.",
        tools=({"name": "get_current_time", "description": "Jam", "parameters": {}},),
    )

    response = asyncio.run(adapter.send(req))

    assert response.provider == "powerbrain"
    assert response.model == "gpt-5"
    assert response.content == "Halo dari PowerBrain!"
    assert captured["method"] == "POST"
    assert captured["url"] == PowerBrainProviderAdapter.BASE_URL
    assert captured["user_agent"] == "Dart/3.5 (dart:io)"
    assert captured["body"]["model"] == "gpt-5"
    assert captured["body"]["action"] == "send_message"
    assert captured["body"]["secret_token"] == "AIChatPowerBrain123@2024"
    assert "tools" not in captured["body"]
    assert captured["body"]["messages"][0]["role"] == "system"
    assert "Jadilah ringkas." in captured["body"]["messages"][0]["content"]
    assert "Gunakan gaya ramah." in captured["body"]["messages"][0]["content"]
    assert captured["body"]["messages"][1] == {"role": "user", "content": "Halo"}


def test_powerbrain_rejects_unapproved_model():
    adapter = PowerBrainProviderAdapter()
    with pytest.raises(ProviderError):
        asyncio.run(adapter.send(ProviderRequest(message="Hi", model="gpt-4o")))


def test_powerbrain_rejects_empty_data():
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={"data": "   "}))
    adapter = PowerBrainProviderAdapter(httpx_transport=transport)
    with pytest.raises(ProviderError):
        asyncio.run(adapter.send(ProviderRequest(message="Hi", model="gpt-5")))


def test_powerbrain_surfaces_http_status_error():
    transport = httpx.MockTransport(lambda req: httpx.Response(429, text="rate limited"))
    adapter = PowerBrainProviderAdapter(httpx_transport=transport)
    with pytest.raises(ProviderHTTPError) as exc_info:
        asyncio.run(adapter.send(ProviderRequest(message="Hi", model="gpt-5")))
    assert exc_info.value.status_code == 429


def test_powerbrain_rejects_invalid_json():
    transport = httpx.MockTransport(lambda req: httpx.Response(200, text="<html>bad</html>"))
    adapter = PowerBrainProviderAdapter(httpx_transport=transport)
    with pytest.raises(ProviderError):
        asyncio.run(adapter.send(ProviderRequest(message="Hi", model="gpt-5")))


def test_powerbrain_handles_timeout():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    adapter = PowerBrainProviderAdapter(httpx_transport=httpx.MockTransport(handler))
    with pytest.raises(ProviderError):
        asyncio.run(adapter.send(ProviderRequest(message="Hi", model="gpt-5")))


def test_powerbrain_rejects_oversized_response():
    transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json={"data": "x" * 200})
    )
    adapter = PowerBrainProviderAdapter(
        max_response_bytes=64,
        httpx_transport=transport,
    )
    with pytest.raises(ProviderError):
        asyncio.run(adapter.send(ProviderRequest(message="Hi", model="gpt-5")))
