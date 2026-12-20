import asyncio
import types

import pytest

from cyhoedduss.app import NexusApplication
from cyhoedduss.errors import ProviderError
from cyhoedduss.providers.base import ProviderRequest, ProviderResponse


def _make_stub_app():
    logs = []
    app = object.__new__(NexusApplication)
    app.selected_provider = "gemini"
    app.selected_model = "gemini-4-hydrogen"
    app.output = logs.append
    return app, logs


def test_send_with_resilience_retries_transient_503():
    app, logs = _make_stub_app()
    calls = []
    sleeps = []

    async def fake_send(provider_id, req):
        calls.append((provider_id, req.model, req.message))
        if len(calls) == 1:
            raise ProviderError("Gemini HTTP 503 (UNAVAILABLE).")
        return ProviderResponse(
            provider=provider_id, model=req.model, content="OK"
        )

    async def fake_sleep(sec):
        sleeps.append(sec)

    app.engine = types.SimpleNamespace(send=fake_send)
    req = ProviderRequest(
        model="gemini-4-hydrogen",
        message="state-tool-result-xyz",
    )
    resp = asyncio.run(
        app._send_with_resilience("gemini", req, sleep_fn=fake_sleep)
    )
    assert resp.content == "OK"
    assert len(calls) == 2
    assert calls[0][2] == calls[1][2] == "state-tool-result-xyz"
    assert sleeps == [1.5]
    assert any("mencoba ulang" in line for line in logs)


def test_send_with_resilience_falls_back_preserving_request_message():
    app, logs = _make_stub_app()
    models_tried = []

    async def fake_send(provider_id, req):
        models_tried.append((req.model, req.message))
        if req.model == "gemini-4-hydrogen":
            raise ProviderError("Gemini HTTP 503 (UNAVAILABLE).")
        return ProviderResponse(
            provider=provider_id, model=req.model, content="FALLBACK_OK"
        )

    async def fake_sleep(sec):
        del sec

    app.engine = types.SimpleNamespace(send=fake_send)
    req = ProviderRequest(
        model="gemini-4-hydrogen",
        message="keep-this-state",
    )
    resp = asyncio.run(
        app._send_with_resilience("gemini", req, retries=1, sleep_fn=fake_sleep)
    )
    assert resp.content == "FALLBACK_OK"
    assert resp.model == "gemini-3.5-flash-lite"
    assert all(msg == "keep-this-state" for _, msg in models_tried)
    assert any("melanjutkan dengan gemini-3.5-flash-lite" in line for line in logs)


def test_send_with_resilience_does_not_retry_auth_error():
    app, _logs = _make_stub_app()
    calls = []

    async def fake_send(provider_id, req):
        calls.append(req.model)
        raise ProviderError("Gemini HTTP 401 (UNAUTHORIZED).")

    app.engine = types.SimpleNamespace(send=fake_send)
    req = ProviderRequest(model="gemini-4-hydrogen", message="hi")
    with pytest.raises(ProviderError):
        asyncio.run(app._send_with_resilience("gemini", req))
    assert len(calls) == 1


def test_fallback_models_cover_all_multi_model_providers():
    app, _logs = _make_stub_app()
    assert app._fallback_models_for("gemini", "gemini-4-hydrogen") == (
        "gemini-3.5-flash-lite",
        "gemini-3-flash-preview",
        "gemini-3.1-flash-lite",
    )
    assert "openai/gpt-oss-20b" in app._fallback_models_for("groq", "openai/gpt-oss-120b")
    assert app._fallback_models_for("zai", "glm-4.7-flash") == ("glm-4.5-flash",)
    assert app._fallback_models_for("cloudflare", "@cf/zai-org/glm-4.7-flash") == (
        "@cf/google/gemma-4-26b-a4b-it",
    )
    assert "openrouter/free" not in app._fallback_models_for("openrouter", "openrouter/free")
    assert len(app._fallback_models_for("aihorde", "koboldcpp/Qwen3-14B")) == 3
    assert app._fallback_models_for("powerbrain", "gpt-5") == ()
    assert app._fallback_models_for("deepseek_web", "deepseek-web") == ()

def test_send_with_resilience_honors_retry_after_and_caps_wait():
    from cyhoedduss.errors import ProviderHTTPError

    app, logs = _make_stub_app()
    sleeps = []
    calls = []

    async def fake_send(provider_id, req):
        calls.append(req.model)
        if len(calls) == 1:
            raise ProviderHTTPError("Groq returned HTTP 429.", 429, retry_after=8.0)
        if len(calls) == 2:
            raise ProviderHTTPError("Groq returned HTTP 429.", 429, retry_after=99.0)
        return ProviderResponse(provider=provider_id, model=req.model, content="OK")

    async def fake_sleep(sec):
        sleeps.append(sec)

    app.engine = types.SimpleNamespace(send=fake_send)
    resp = asyncio.run(
        app._send_with_resilience(
            "groq",
            ProviderRequest(model="openai/gpt-oss-20b", message="hi"),
            retries=2,
            max_retry_after=30.0,
            sleep_fn=fake_sleep,
        )
    )
    assert resp.content == "OK"
    assert sleeps == [8.0, 30.0]
    assert any("menunggu 8.0s" in line for line in logs)
    assert any("menunggu 30.0s" in line for line in logs)
