"""Unit tests for exposing cached new_candidates labeled [baru] without altering defaults/fallback."""

import json
from unittest.mock import MagicMock

import pytest

from cyhoedduss.app import NexusApplication
from cyhoedduss.errors import ValidationError
from cyhoedduss.providers.model_discovery import get_cached_new_candidates


def _write_cache(tmp_path, payload):
    path = tmp_path / "model_discovery_cache.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _make_app_stub(provider_id, cache_path):
    app = NexusApplication.__new__(NexusApplication)
    app.selected_provider = provider_id
    app.selected_model = None
    app._use_discovery_cache = True
    app._discovery_cache_path = cache_path
    app._model_cooldowns = {}
    app._model_status_cache = {}
    app.config = MagicMock()
    app._render_connection_status = MagicMock()
    app._refresh_menu_screen = MagicMock()
    app._pause_menu_result = MagicMock()
    outputs = []
    app.output = outputs.append
    return app, outputs


def test_get_cached_new_candidates_filters_verified_and_missing(tmp_path):
    cache_path = _write_cache(
        tmp_path,
        {
            "openrouter": {
                "fetched_at": 1000.0,
                "models": [
                    {"id": "openrouter/free"},
                    {"id": "vendor/brand-new-model:free"},
                    {"id": "vendor/paid-model"},
                    {"id": "~z-ai/glm-latest:free"},
                    {"id": "~recursive/flint-latest:free"},
                ],
            }
        },
    )
    assert get_cached_new_candidates(
        "openrouter",
        ("openrouter/free",),
        cache_path=cache_path,
    ) == ("vendor/brand-new-model:free",)
    assert get_cached_new_candidates(
        "groq",
        ("llama-3.3-70b-versatile",),
        cache_path=cache_path,
    ) == ()
    assert get_cached_new_candidates(
        "powerbrain",
        ("gpt-5",),
        cache_path=cache_path,
    ) == ()


def test_menu_model_labels_new_candidates_baru_and_allows_manual_select(tmp_path):
    cache_path = _write_cache(
        tmp_path,
        {
            "openrouter": {
                "fetched_at": 1000.0,
                "models": [
                    {"id": "openrouter/free"},
                    {"id": "vendor/try-me:free"},
                ],
            }
        },
    )
    app, outputs = _make_app_stub("openrouter", cache_path)
    new_index = len(app.VERIFIED_OPENROUTER_MODELS) + 1
    inputs = iter([str(new_index)])
    app.input_fn = lambda _p="": next(inputs)

    app._menu_model()

    assert any("vendor/try-me:free [baru]" in line for line in outputs)
    assert app.selected_model == "vendor/try-me:free"
    assert any("[baru]" in line and "auto-fallback" in line for line in outputs)
    assert "vendor/try-me:free" not in app._fallback_models_for("openrouter", "openrouter/free")


def test_list_models_displays_new_candidates_baru(tmp_path):
    cache_path = _write_cache(
        tmp_path,
        {
            "gemini": {
                "fetched_at": 1000.0,
                "models": [
                    {"id": "gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                    {"id": "gemini-3.0-exp", "supportedGenerationMethods": ["generateContent"]},
                ],
            }
        },
    )
    app, outputs = _make_app_stub("gemini", cache_path)

    app._list_gemini_models()

    assert any("gemini-3.0-exp [baru]" in line for line in outputs)


def test_select_model_rejects_unknown_unverified_model(tmp_path):
    cache_path = _write_cache(tmp_path, {})
    app, _ = _make_app_stub("gemini", cache_path)

    with pytest.raises(ValidationError):
        app._select_model("gemini-does-not-exist")
