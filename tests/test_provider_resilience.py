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
            "gemini",
            ProviderRequest(model="gemini-4-hydrogen", message="hi"),
            retries=2,
            max_retry_after=30.0,
            sleep_fn=fake_sleep,
        )
    )
    assert resp.content == "OK"
    assert sleeps == [8.0, 30.0]
    assert any("menunggu 8.0s" in line for line in logs)
    assert any("menunggu 30.0s" in line for line in logs)

def test_groq_fast_fallback_skips_cooldown_without_waiting():
    from cyhoedduss.errors import ProviderHTTPError

    app, logs = _make_stub_app()
    app.selected_provider = "groq"
    app.selected_model = "openai/gpt-oss-20b"
    clock = [100.0]
    sleeps = []
    calls = []

    async def fake_sleep(sec):
        sleeps.append(sec)
        clock[0] += sec

    async def fake_send(provider_id, req):
        calls.append(req.model)
        if req.model == "openai/gpt-oss-20b":
            raise ProviderHTTPError("Groq HTTP 429.", 429, retry_after=34.0)
        return ProviderResponse(provider=provider_id, model=req.model, content="OK")

    app.engine = types.SimpleNamespace(send=fake_send)
    r1 = asyncio.run(
        app._send_with_resilience(
            "groq",
            ProviderRequest(model="openai/gpt-oss-20b", message="step1"),
            sleep_fn=fake_sleep,
            now_fn=lambda: clock[0],
        )
    )
    assert r1.model == "openai/gpt-oss-120b"
    assert sleeps == []
    assert calls == ["openai/gpt-oss-20b", "openai/gpt-oss-120b"]
    assert any("retry-after 34.0s" in line for line in logs)

    # Next step still inside cooldown skips 20b immediately
    clock[0] += 10.0
    calls.clear()
    r2 = asyncio.run(
        app._send_with_resilience(
            "groq",
            ProviderRequest(model="openai/gpt-oss-20b", message="step2"),
            sleep_fn=fake_sleep,
            now_fn=lambda: clock[0],
        )
    )
    assert r2.model == "openai/gpt-oss-120b"
    assert calls == ["openai/gpt-oss-120b"]
    assert sleeps == []


def test_groq_waits_shortest_cooldown_when_all_models_rate_limited():
    from cyhoedduss.errors import ProviderHTTPError

    app, logs = _make_stub_app()
    app.selected_provider = "groq"
    app.selected_model = "openai/gpt-oss-20b"
    clock = [200.0]
    sleeps = []
    attempts = {"openai/gpt-oss-20b": 0, "openai/gpt-oss-120b": 0, "qwen/qwen3.8-27b": 0}
    ra_map = {"openai/gpt-oss-20b": 40.0, "openai/gpt-oss-120b": 12.0, "qwen/qwen3.8-27b": 25.0}

    async def fake_sleep(sec):
        sleeps.append(sec)
        clock[0] += sec

    async def fake_send(provider_id, req):
        attempts[req.model] += 1
        if attempts[req.model] == 1:
            raise ProviderHTTPError("Groq HTTP 429.", 429, retry_after=ra_map[req.model])
        return ProviderResponse(provider=provider_id, model=req.model, content="RECOVERED")

    app.engine = types.SimpleNamespace(send=fake_send)
    resp = asyncio.run(
        app._send_with_resilience(
            "groq",
            ProviderRequest(model="openai/gpt-oss-20b", message="heavy"),
            sleep_fn=fake_sleep,
            now_fn=lambda: clock[0],
        )
    )
    assert resp.content == "RECOVERED"
    assert resp.model == "openai/gpt-oss-120b"
    assert sleeps == [12.0]
    assert any("menunggu 12.0s" in line for line in logs)
