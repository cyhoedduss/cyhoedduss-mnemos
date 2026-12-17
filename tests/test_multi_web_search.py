import asyncio
import json

import httpx
import pytest

from cyhoedduss.config.manager import ConfigManager
from cyhoedduss.errors import ConfigError, ProviderError
from cyhoedduss.web_search import (
    BraveWebSearchClient,
    MultiWebSearchClient,
    SerperWebSearchClient,
    TavilyWebSearchClient,
)


def test_tavily_brave_serper_clients_parse_results():
    def tavily_handler(request):
        assert request.url.host == "api.tavily.com"
        return httpx.Response(
            200,
            json={
                "results": [
                    {"title": "T1", "url": "https://example.com/t1", "content": "Halo Tavily"}
                ]
            },
        )

    def brave_handler(request):
        assert request.headers.get("X-Subscription-Token") == "brave-key"
        return httpx.Response(
            200,
            json={
                "web": {
                    "results": [
                        {"title": "B1", "url": "https://example.com/b1", "description": "Halo Brave"}
                    ]
                }
            },
        )

    def serper_handler(request):
        body = json.loads(request.content.decode("utf-8"))
        assert body["q"] == "python"
        return httpx.Response(
            200,
            json={
                "organic": [
                    {"title": "S1", "link": "https://example.com/s1", "snippet": "Halo Serper"}
                ]
            },
        )

    ctx, src = asyncio.run(
        TavilyWebSearchClient("tv-key", httpx_transport=httpx.MockTransport(tavily_handler)).search("python")
    )
    assert src == (("T1", "https://example.com/t1"),)
    assert "Halo Tavily" in ctx

    ctx, src = asyncio.run(
        BraveWebSearchClient("brave-key", httpx_transport=httpx.MockTransport(brave_handler)).search("python")
    )
    assert src == (("B1", "https://example.com/b1"),)
    assert "Halo Brave" in ctx

    ctx, src = asyncio.run(
        SerperWebSearchClient("serp-key", httpx_transport=httpx.MockTransport(serper_handler)).search("python")
    )
    assert src == (("S1", "https://example.com/s1"),)
    assert "Halo Serper" in ctx


def test_multi_search_falls_back_when_duckduckgo_blocked():
    class _FailDDG:
        async def fetch_page(self, url):
            return url, ""

        async def search(self, query):
            raise ProviderError("DNS/SSL blocked")

    class _GoodTavily:
        async def search(self, query):
            return f"Hasil untuk {query}", (("Android 18", "https://developer.android.com"),)

    multi = MultiWebSearchClient(
        primary="duckduckgo",
        clients={"duckduckgo": _FailDDG(), "tavily": _GoodTavily()},
    )
    ctx, src = asyncio.run(multi.search("Android 18"))
    assert multi.last_engine == "tavily"
    assert src == (("Android 18", "https://developer.android.com"),)
    assert "Android 18" in ctx


def test_config_manager_validates_web_search_engine(tmp_path):
    cfg = ConfigManager(tmp_path / "config.json")
    assert cfg.get("web_search_engine") == "auto"
    cfg.update(web_search_engine="tavily")
    assert cfg.get("web_search_engine") == "tavily"
    with pytest.raises(ConfigError):
        cfg.update(web_search_engine="google_invalid")
