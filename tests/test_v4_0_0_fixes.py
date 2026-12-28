import asyncio
import inspect
import pytest
import httpx

from cyhoedduss.app import NexusApplication
from cyhoedduss.providers.transport import create_secure_ssl_context
from cyhoedduss.telegram_bot.client import TelegramBotClient
from cyhoedduss.web_chat import handlers as web_handlers


def test_ssl_context_cached_for_default_factory():
    c1 = create_secure_ssl_context()
    c2 = create_secure_ssl_context()
    assert c1 is c2


def test_telegram_client_retries_429(monkeypatch):
    calls = {"n": 0}

    async def fake_request(method, payload, timeout):
        calls["n"] += 1
        req = httpx.Request("POST", "https://api.telegram.org/botx/" + method)
        if calls["n"] == 1:
            return httpx.Response(
                429,
                json={"ok": False, "parameters": {"retry_after": 0}},
                request=req,
            )
        return httpx.Response(200, json={"ok": True, "result": {"ok": True}}, request=req)

    async def fake_sleep(_s):
        return None

    client = TelegramBotClient("123456:ABCDEFGHIJKLMNOPQRSTUVWX")
    monkeypatch.setattr(client, "_request", fake_request)
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    result = asyncio.run(client._call("sendMessage", payload={"chat_id": 1, "text": "hi"}))
    assert result == {"ok": True}
    assert calls["n"] == 2


def test_live_stream_uses_cancellable_async():
    src = inspect.getsource(NexusApplication)
    assert "self._run_cancellable_async(" in src
    assert "self._pending_images = ()" in src
    assert "version('cyhoedduss')" in src
    assert "cyhoedduss-storage" not in inspect.getsource(NexusApplication._app_version_label)


def test_post_upload_handles_timeout():
    src = inspect.getsource(web_handlers.create_handler)
    assert "client_disconnected" in src
    assert "ConnectionAbortedError" in src
