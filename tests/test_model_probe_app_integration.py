"""Integration tests for manual P probe, badges, fallback ordering, and passive promotion."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from cyhoedduss.app import NexusApplication
from cyhoedduss.providers.model_probe import (
    get_probe_entry,
    record_probe_result,
    record_usage_outcome,
)


def _make_stub(tmp_path, provider_id="openrouter", discovery_models=()):
    dcache = tmp_path / "model_discovery_cache.json"
    dcache.write_text(
        json.dumps({provider_id: {"fetched_at": 1000.0, "models": list(discovery_models)}}),
        encoding="utf-8",
    )
    pcache = tmp_path / "model_probe_cache.json"
    app = NexusApplication.__new__(NexusApplication)
    app.selected_provider = provider_id
    app.selected_model = None
    app._use_discovery_cache = True
    app._discovery_cache_path = dcache
    app._probe_cache_path = pcache
    app._model_cooldowns = {}
    app._model_status_cache = {}
    app.color = False
    app.config = MagicMock()
    app._render_connection_status = MagicMock()
    app._refresh_menu_screen = MagicMock()
    app._pause_menu_result = MagicMock()
    outputs = []
    app.output = outputs.append
    return app, outputs, pcache


def test_fallback_orders_preferred_ahead_of_curated_and_promoted_at_tail(tmp_path):
    app, _, pcache = _make_stub(
        tmp_path,
        "openrouter",
        discovery_models=[
            {"id": "openrouter/free"},
            {"id": "google/gemma-4-26b-a4b-it:free"},
            {"id": "nvidia/nemotron-3.5-lightning:free"},
            {"id": "vendor/utama:free"},
            {"id": "vendor/promoted:free"},
        ],
    )
    for i in range(8):
        record_usage_outcome("openrouter", "vendor/utama:free", chat_ok=True, tool_ok=(i < 2), cache_path=pcache)
    record_usage_outcome("openrouter", "vendor/utama:free", chat_ok=True, tool_ok=False, cache_path=pcache)
    record_usage_outcome("openrouter", "vendor/utama:free", chat_ok=True, tool_ok=False, cache_path=pcache)

    record_probe_result("openrouter", "vendor/promoted:free", chat_ok=True, tool_ok=True, cache_path=pcache)

    fb = app._fallback_models_for("openrouter", "openrouter/free", limit=4)
    assert fb[0] == "vendor/utama:free"
    assert "google/gemma-4-26b-a4b-it:free" in fb
    assert fb[-1] == "vendor/promoted:free"
    assert app.selected_model is None


def test_menu_model_manual_p_probe_updates_badge(tmp_path):
    app, outputs, pcache = _make_stub(
        tmp_path,
        "openrouter",
        discovery_models=[
            {"id": "openrouter/free"},
            {"id": "vendor/try-probe:free"},
        ],
    )
    app._probe_model_capabilities = lambda prov, model: (
        record_probe_result(prov, model, chat_ok=True, tool_ok=True, cache_path=pcache),
        ("promoted", "confirmed"),
    )[1]

    inputs = iter(["p", "", "y", "0"])
    app.input_fn = lambda _p="": next(inputs)
    app._menu_model()

    assert any("P. Probe kandidat baru" in line for line in outputs)
    assert any("Hasil probe vendor/try-probe:free: PROMOTED" in line for line in outputs)
    assert any("vendor/try-probe:free [terverifikasi]" in line for line in outputs)


def test_passive_outcome_ignores_verified_models_and_429(tmp_path):
    app, _, pcache = _make_stub(tmp_path, "openrouter")

    app._record_passive_model_outcome("openrouter", "openrouter/free", response=SimpleNamespace(tool_calls=({"id": "1"},)))
    assert get_probe_entry("openrouter", "openrouter/free", cache_path=pcache) is None

    app._record_passive_model_outcome("openrouter", "vendor/live-new:free", response=SimpleNamespace(tool_calls=({"id": "1"},), content=""))
    entry_mid = get_probe_entry("openrouter", "vendor/live-new:free", cache_path=pcache)
    assert entry_mid is not None and entry_mid["tool_ok"] is True and entry_mid["status"] == "untested"

    app._record_passive_model_outcome("openrouter", "vendor/live-new:free", response=SimpleNamespace(tool_calls=(), content="Halo, ada yang bisa dibantu?"))
    entry = get_probe_entry("openrouter", "vendor/live-new:free", cache_path=pcache)
    assert entry is not None and entry["status"] == "promoted"

    err_429 = RuntimeError("rate limit exceeded")
    err_429.status_code = 429
    app._record_passive_model_outcome("openrouter", "vendor/live-new:free", exc=err_429)
    entry_after = get_probe_entry("openrouter", "vendor/live-new:free", cache_path=pcache)
    assert entry_after["status"] == "promoted"


def test_option_a_notifies_on_preferred_and_replaces_failed_default(tmp_path):
    app, outputs, pcache = _make_stub(
        tmp_path,
        "openrouter",
        discovery_models=[
            {"id": "openrouter/free"},
            {"id": "vendor/utama:free"},
            {"id": "vendor/dead:free"},
        ],
    )
    app.selected_model = "openrouter/free"
    app.config.get.side_effect = lambda k, d=None: {
        "default_provider": "openrouter",
        "default_model": "openrouter/free",
    }.get(k, d)

    # Healthy default model stays untouched when candidate reaches [utama].
    for i in range(12):  # 2 tool calls + 10 chat replies
        app._record_passive_model_outcome(
            "openrouter",
            "vendor/utama:free",
            response=SimpleNamespace(tool_calls=({"id": str(i)},) if i < 2 else (), content="ok"),
        )
    assert app.selected_model == "openrouter/free"
    assert any("naik ke [utama]" in line for line in outputs)

    # When active/default model hits 3 real permanent failures, Option A swaps to [utama].
    app.selected_model = "vendor/dead:free"
    app.config.get.side_effect = lambda k, d=None: {
        "default_provider": "openrouter",
        "default_model": "vendor/dead:free",
    }.get(k, d)
    err_404 = RuntimeError("not found")
    err_404.status_code = 404
    for _ in range(3):
        app._record_passive_model_outcome("openrouter", "vendor/dead:free", exc=err_404)

    assert app.selected_model == "vendor/utama:free"
    app.config.update.assert_called_with(default_model="vendor/utama:free")
    assert any("otomatis dialihkan ke vendor/utama:free [utama]" in line for line in outputs)
