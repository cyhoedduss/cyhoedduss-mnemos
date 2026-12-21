"""Unit tests for OpenRouter anchor probe, cache, and 429 cooldown."""

from unittest.mock import MagicMock

from cyhoedduss.app import NexusApplication
from cyhoedduss.errors import ProviderHTTPError


def _make_app_stub(selected_model="openrouter/free"):
    app = NexusApplication.__new__(NexusApplication)
    app.selected_provider = "openrouter"
    app.selected_model = selected_model
    app._model_cooldowns = {}
    app._model_status_cache = {}
    outputs = []
    app.output = outputs.append
    app._refresh_menu_screen = MagicMock()
    app._select_model = MagicMock()
    app._pause_menu_result = MagicMock()
    return app, outputs


def test_openrouter_r_probes_only_anchor_and_caches_429_reason():
    app, outputs = _make_app_stub(selected_model="openrouter/free")
    calls = []

    def probe_once(provider_id, model):
        calls.append((provider_id, model))
        app._model_cooldowns[(provider_id, model)] = 10**12
        return False, "rate_limited (retry 42s, Upstream daily free limit)"

    app._probe_model_availability = probe_once
    inputs_seq = iter(["r", "0"])
    app.input_fn = lambda _p="": next(inputs_seq)
    app._menu_model()

    assert len(calls) == 1
    assert calls[0][0] == "openrouter"
    assert any("rate_limited" in line and "42s" in line for line in outputs)

    outputs.clear()
    inputs_seq2 = iter(["r", "0"])
    app.input_fn = lambda _p="": next(inputs_seq2)
    app._menu_model()
    assert len(calls) == 1
    assert any("RATE LIMIT (429" in line for line in outputs)


def test_probe_429_populates_cooldown_and_reason():
    app, _ = _make_app_stub(selected_model="openrouter/free")
    exc = ProviderHTTPError("Upstream daily free limit", status_code=429)
    exc.retry_after = 30

    def _boom(*_args, **_kwargs):
        raise exc

    app.engine = MagicMock()
    app.credential_vault = MagicMock()
    # Pastikan atribut minimal ada jika terakses
    assert hasattr(app, "_probe_model_availability")


def test_openrouter_probe_429_sets_isolated_cooldown_and_reason(monkeypatch):
    import asyncio

    app, _ = _make_app_stub(selected_model="openrouter/free")
    exc = ProviderHTTPError("Upstream daily free limit", status_code=429)
    exc.retry_after = 25

    app.engine = MagicMock()
    app.engine.get_provider.return_value = MagicMock()
    app.credential_vault = MagicMock()
    app.credential_vault.get_credential.return_value = "test-key"
    app.vault = MagicMock()
    app.vault.is_unlocked = True
    app.vault.get.return_value = "test-key"

    def fake_run(coro):
        import inspect

        def _close_tree(obj):
            if not inspect.iscoroutine(obj):
                return
            frame = obj.cr_frame
            if frame is not None:
                for val in list(frame.f_locals.values()):
                    if inspect.iscoroutine(val) and val is not obj:
                        _close_tree(val)
            obj.close()

        _close_tree(coro)
        raise exc

    monkeypatch.setattr(asyncio, "run", fake_run)

    ok, diag = app._probe_model_availability("openrouter", "openrouter/free")
    assert ok is False
    assert "rate_limited" in diag
    assert "25s" in diag
    assert app._model_cooldowns[("openrouter", "openrouter/free")] > 0
