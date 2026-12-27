import asyncio
import httpx
import pytest

from cyhoedduss.errors import ProviderError
from cyhoedduss.web_search import (
    DuckDuckGoWebSearchClient,
    _is_safe_public_url,
    parse_duckduckgo_html,
)


SAMPLE_DDG_HTML = """
<html><body>
  <div class="result">
    <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.python.org%2F3%2F">Python 3 Docs</a>
    <a class="result__snippet">Official Python documentation.</a>
  </div>
  <div class="result">
    <a class="result__a" href="https://pypi.org/project/httpx/">HTTPX on PyPI</a>
    <a class="result__snippet">Next-generation HTTP client for Python.</a>
  </div>
  <div class="result">
    <a class="result__a" href="javascript:alert(1)">Bad Link</a>
    <a class="result__snippet">Should be ignored.</a>
  </div>
</body></html>
"""

SAMPLE_PAGE_HTML = """
<html>
  <head><title>Python 3.14 Notes</title><script>var secret=1;</script></head>
  <body><h1>What is New</h1><p>Faster interpreter and improved typing.</p></body>
</html>
"""


def test_parse_duckduckgo_html_extracts_valid_links_and_filters_unsafe():
    results = parse_duckduckgo_html(SAMPLE_DDG_HTML)
    assert len(results) == 2
    assert results[0].title == "Python 3 Docs"
    assert results[0].url == "https://docs.python.org/3/"
    assert results[0].snippet == "Official Python documentation."
    assert results[1].url == "https://pypi.org/project/httpx/"


def test_duckduckgo_client_searches_and_reads_top_link_contents():
    async def handler(request):
        if str(request.url) == "https://html.duckduckgo.com/html/":
            return httpx.Response(200, text=SAMPLE_DDG_HTML)
        if str(request.url) == "https://docs.python.org/3/":
            return httpx.Response(
                200,
                text=SAMPLE_PAGE_HTML,
                headers={"content-type": "text/html; charset=utf-8"},
            )
        return httpx.Response(404, text="Not Found")

    client = DuckDuckGoWebSearchClient(
        httpx_transport=httpx.MockTransport(handler)
    )
    context_text, sources = asyncio.run(client.search("python docs"))

    assert "[CYHOEDDUSS WEB SEARCH RESULTS]" in context_text
    assert "Python 3 Docs" in context_text
    assert "Faster interpreter and improved typing." in context_text
    assert "var secret=1;" not in context_text
    assert sources == (
        ("Python 3 Docs", "https://docs.python.org/3/"),
        ("HTTPX on PyPI", "https://pypi.org/project/httpx/"),
    )


def test_duckduckgo_client_reads_explicit_url_in_query():
    async def handler(request):
        if str(request.url) == "https://example.com/artikel":
            return httpx.Response(
                200,
                text=SAMPLE_PAGE_HTML,
                headers={"content-type": "text/html"},
            )
        return httpx.Response(404)

    client = DuckDuckGoWebSearchClient(
        httpx_transport=httpx.MockTransport(handler)
    )
    context_text, sources = asyncio.run(
        client.search("Tolong rangkum https://example.com/artikel")
    )

    assert "Python 3.14 Notes" in context_text
    assert "Faster interpreter and improved typing." in context_text
    assert sources == (("Python 3.14 Notes", "https://example.com/artikel"),)


def test_safe_public_url_blocks_loopback_and_private_networks():
    assert _is_safe_public_url("https://example.com/docs") is True
    assert _is_safe_public_url("http://127.0.0.1:8080/") is False
    assert _is_safe_public_url("http://localhost:3000/") is False
    assert _is_safe_public_url("http://192.168.1.1/") is False
    assert _is_safe_public_url("file:///etc/passwd") is False


def test_duckduckgo_client_raises_provider_error_on_http_failure():
    async def handler(request):
        return httpx.Response(503, text="Service Unavailable")

    client = DuckDuckGoWebSearchClient(
        httpx_transport=httpx.MockTransport(handler)
    )
    with pytest.raises(ProviderError, match="HTTP 503"):
        asyncio.run(client.search("python docs"))


def test_unwrap_duckduckgo_url_does_not_double_decode(monkeypatch):
    from urllib.parse import quote
    from cyhoedduss.web_search import _unwrap_duckduckgo_url

    monkeypatch.setattr("cyhoedduss.web_search._is_safe_public_url", lambda _url: True)
    inner = "https://example.com/search?q=a%26b&page=1"
    ddg = f"https://duckduckgo.com/l/?uddg={quote(inner, safe='')}"
    assert _unwrap_duckduckgo_url(ddg) == inner


def test_read_url_follows_safe_redirects_and_blocks_private_target(monkeypatch):
    monkeypatch.setattr(
        "cyhoedduss.web_search._resolve_safe_public_url",
        lambda u: (False, None) if "127.0.0.1" in u else (True, "93.184.216.34"),
    )

    async def safe_handler(request):
        if str(request.url) == "https://example.com/start":
            return httpx.Response(302, headers={"Location": "/final"})
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="<html><title>Final</title><body><p>Isi tujuan redirect aman.</p></body></html>",
        )

    client = DuckDuckGoWebSearchClient(httpx_transport=httpx.MockTransport(safe_handler))
    title, body = asyncio.run(client.fetch_page("https://example.com/start"))
    assert title == "Final"
    assert "redirect aman" in body

    async def ssrf_handler(request):
        return httpx.Response(302, headers={"Location": "http://127.0.0.1:8080/secret"})

    client_ssrf = DuckDuckGoWebSearchClient(httpx_transport=httpx.MockTransport(ssrf_handler))
    assert asyncio.run(client_ssrf.fetch_page("https://example.com/evil")) == ("", "")
