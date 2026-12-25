import asyncio

import httpx

from cyhoedduss.app import NexusApplication
from cyhoedduss.providers import model_discovery as d

ACCT = "a" * 32
CF = "@cf/zai-org/glm-4.7-flash"


def _run(prov, path, handler, **kw):
    return asyncio.run(d.discover_models_with_cache(
        prov, (), "k", account_id=ACCT, cache_path=path,
        httpx_transport=httpx.MockTransport(handler), **kw))


def test_cloudflare_uses_name_not_uuid(tmp_path):
    path = tmp_path / "model_discovery_cache.json"
    result = _run("cloudflare", path, lambda r: httpx.Response(
        200, json={"result": [{"id": "uuid-1", "name": CF}]}))
    assert result.new_candidates == (CF,)


def test_gemini_reads_all_pages(tmp_path):
    path = tmp_path / "model_discovery_cache.json"

    def handler(request):
        if "pageToken" in str(request.url):
            return httpx.Response(200, json={"models": [{"name": "models/b"}]})
        return httpx.Response(200, json={
            "models": [{"name": "models/a"}], "nextPageToken": "t"})

    _run("gemini", path, handler)
    assert d.get_cached_catalog_ids("gemini", cache_path=path) == {"a", "b"}


def test_retired_detection_and_fallback_filter(tmp_path):
    path = tmp_path / "model_discovery_cache.json"
    _run("groq", path, lambda r: httpx.Response(200, json={"data": [{"id": "alive"}]}))
    app = NexusApplication.__new__(NexusApplication)
    app._discovery_cache_path = path
    app._probe_cache_path = tmp_path / "model_probe_cache.json"
    assert app._active_model_is_unhealthy("groq", "gone")
    assert not app._active_model_is_unhealthy("groq", "alive")
    app._promoted_candidate_models_for = lambda p: (("gone", "alive"), ())
    models = app._fallback_models_for("groq", "other")
    assert "gone" not in models and "alive" in models


def test_failed_force_refresh_keeps_old_cache(tmp_path):
    path = tmp_path / "model_discovery_cache.json"
    _run("groq", path, lambda r: httpx.Response(200, json={"data": [{"id": "alive"}]}))
    result = _run("groq", path, lambda r: httpx.Response(401, json={}), force_refresh=True)
    assert result.from_cache
