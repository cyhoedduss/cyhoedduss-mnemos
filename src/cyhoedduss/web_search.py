"""Client-side HTTPS web search and safe link reader for CYHOEDDUSS."""

import asyncio
from dataclasses import dataclass
from html.parser import HTMLParser
import ipaddress
import re
import socket
from urllib.parse import parse_qs, urljoin, urlparse

import httpx

from .errors import ProviderError
from .providers.transport import create_secure_ssl_context


SEARCH_URL = "https://html.duckduckgo.com/html/"
MAX_RESULTS = 5
MAX_FETCHED_PAGES = 2
MAX_SNIPPET_LENGTH = 280
MAX_TITLE_LENGTH = 140
MAX_PAGE_BYTES = 500_000
MAX_REDIRECTS = 4
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
MAX_PAGE_EXCERPT_CHARS = 1_500
DEFAULT_SEARCH_CACHE_TTL = 300.0
DEFAULT_PAGE_CACHE_TTL = 900.0
DEFAULT_CACHE_MAX_ENTRIES = 50


class _TTLCache:
    """Small in-memory LRU cache with monotonic TTL expiration."""

    def __init__(self, *, ttl: float, max_entries: int = DEFAULT_CACHE_MAX_ENTRIES):
        from collections import OrderedDict
        self._ttl = float(ttl)
        self._max_entries = max(1, int(max_entries))
        self._data: OrderedDict = OrderedDict()

    def get(self, key):
        import time
        entry = self._data.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if time.monotonic() >= expires_at:
            self._data.pop(key, None)
            return None
        self._data.move_to_end(key)
        return value

    def set(self, key, value) -> None:
        import time
        self._data[key] = (time.monotonic() + self._ttl, value)
        self._data.move_to_end(key)
        while len(self._data) > self._max_entries:
            self._data.popitem(last=False)

    def clear(self) -> None:
        self._data.clear()


_SEARCH_CACHE = _TTLCache(ttl=DEFAULT_SEARCH_CACHE_TTL)
_PAGE_CACHE = _TTLCache(ttl=DEFAULT_PAGE_CACHE_TTL)
URL_PATTERN = re.compile(r"https?://[^\s<>()\[\]\"']+")


@dataclass(frozen=True)
class WebSearchResult:
    title: str
    url: str
    snippet: str = ""
    page_excerpt: str = ""


def _is_disallowed_ip(addr) -> bool:
    return (
        not addr.is_global
        or addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def _resolve_safe_public_url(raw_url: str) -> tuple[bool, str | None]:
    if not isinstance(raw_url, str) or not raw_url.strip():
        return False, None
    parsed = urlparse(raw_url.strip())
    if parsed.scheme not in ("http", "https"):
        return False, None
    if parsed.username is not None or parsed.password is not None:
        return False, None
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "localhost.localdomain"):
        return False, None
    if host.endswith(".local") or host.endswith(".internal") or host.endswith(".localhost"):
        return False, None
    try:
        addr = ipaddress.ip_address(host)
        if _is_disallowed_ip(addr):
            return False, None
        return True, str(addr)
    except ValueError:
        pass
    first_ip: str | None = None
    try:
        infos = socket.getaddrinfo(host, None)
        for info in infos:
            ip_str = info[4][0].split("%")[0]
            try:
                resolved = ipaddress.ip_address(ip_str)
            except ValueError:
                continue
            if _is_disallowed_ip(resolved):
                return False, None
            if first_ip is None:
                first_ip = str(resolved)
    except (OSError, UnicodeError):
        return False, None
    if first_ip is None:
        return False, None
    return True, first_ip


def _is_safe_public_url(raw_url: str) -> bool:
    return _resolve_safe_public_url(raw_url)[0]


def _unwrap_duckduckgo_url(raw_url: str) -> str:
    if not isinstance(raw_url, str):
        return ""
    candidate = raw_url.strip()
    if candidate.startswith("//"):
        candidate = "https:" + candidate
    parsed = urlparse(candidate)
    if parsed.netloc.endswith("duckduckgo.com") and parsed.path.startswith("/l/"):
        qs = parse_qs(parsed.query)
        target = qs.get("uddg", [""])[0]
        if target:
            candidate = target.strip()
    if not _is_safe_public_url(candidate):
        return ""
    return candidate


def extract_urls_from_text(text: str, *, limit: int = MAX_FETCHED_PAGES) -> list[str]:
    if not isinstance(text, str) or not text:
        return []
    found = []
    seen = set()
    for raw in URL_PATTERN.findall(text):
        cleaned = raw.rstrip(".,;:!?")
        if cleaned in seen or not _is_safe_public_url(cleaned):
            continue
        seen.add(cleaned)
        found.append(cleaned)
        if len(found) >= limit:
            break
    return found


class _DuckDuckGoHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results: list[WebSearchResult] = []
        self._in_link = False
        self._in_snippet = False
        self._current_href = ""
        self._current_title: list[str] = []
        self._current_snippet: list[str] = []
        self._pending_title = ""
        self._pending_url = ""

    def handle_starttag(self, tag, attrs):
        attr_map = dict(attrs)
        classes = (attr_map.get("class") or "").split()
        if tag == "a" and "result__a" in classes:
            self._in_link = True
            self._current_href = attr_map.get("href") or ""
            self._current_title = []
        elif "result__snippet" in classes:
            self._in_snippet = True
            self._current_snippet = []

    def handle_data(self, data):
        if self._in_link:
            self._current_title.append(data)
        elif self._in_snippet:
            self._current_snippet.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._in_link:
            self._in_link = False
            title = " ".join("".join(self._current_title).split())[:MAX_TITLE_LENGTH]
            url = _unwrap_duckduckgo_url(self._current_href)
            if title and url:
                self._pending_title = title
                self._pending_url = url
        elif self._in_snippet and tag in ("a", "div", "span", "td"):
            self._in_snippet = False
            snippet = " ".join("".join(self._current_snippet).split())[:MAX_SNIPPET_LENGTH]
            if self._pending_title and self._pending_url:
                self.results.append(
                    WebSearchResult(
                        title=self._pending_title,
                        url=self._pending_url,
                        snippet=snippet,
                    )
                )
                self._pending_title = ""
                self._pending_url = ""


class _PageTextHTMLParser(HTMLParser):
    _SKIP_TAGS = frozenset({"script", "style", "noscript", "svg", "iframe", "head"})

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_title = False
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        tag_lower = tag.lower()
        if tag_lower in self._SKIP_TAGS:
            self._skip_depth += 1
        if tag_lower == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        tag_lower = tag.lower()
        if tag_lower in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        if tag_lower == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title_parts.append(data)
        elif self._skip_depth == 0:
            self.text_parts.append(data)


def extract_page_text(html_text: str, *, max_chars: int = MAX_PAGE_EXCERPT_CHARS) -> tuple[str, str]:
    if not isinstance(html_text, str) or not html_text.strip():
        return "", ""
    parser = _PageTextHTMLParser()
    parser.feed(html_text)
    title = " ".join("".join(parser.title_parts).split())[:MAX_TITLE_LENGTH]
    body = " ".join("".join(parser.text_parts).split())[:max_chars]
    return title, body


def parse_duckduckgo_html(html_text: str, *, max_results: int = MAX_RESULTS) -> list[WebSearchResult]:
    if not isinstance(html_text, str) or not html_text.strip():
        return []
    parser = _DuckDuckGoHTMLParser()
    parser.feed(html_text)
    if parser._pending_title and parser._pending_url:
        parser.results.append(
            WebSearchResult(
                title=parser._pending_title,
                url=parser._pending_url,
                snippet="",
            )
        )
    seen = set()
    unique = []
    for item in parser.results:
        if item.url in seen:
            continue
        seen.add(item.url)
        unique.append(item)
        if len(unique) >= max_results:
            break
    return unique


def format_search_context(query: str, results: list[WebSearchResult]) -> str:
    if not results:
        return (
            "[CYHOEDDUSS WEB SEARCH RESULTS]\n"
            f"Query: {query}\n"
            "Tidak ada hasil pencarian web yang ditemukan. Jawab dengan jujur jika informasi terkini tidak tersedia."
        )
    lines = [
        "[CYHOEDDUSS WEB SEARCH RESULTS]",
        f"Query: {query}",
        "Gunakan ringkasan hasil pencarian dan isi halaman berikut sebagai referensi faktual terkini:",
    ]
    for idx, item in enumerate(results, 1):
        entry = f"{idx}. {item.title} ({item.url})"
        if item.snippet:
            entry += f"\n   Cuplikan: {item.snippet}"
        if item.page_excerpt:
            entry += f"\n   Isi halaman: {item.page_excerpt}"
        lines.append(entry)
    return "\n".join(lines)


class DuckDuckGoWebSearchClient:
    """Verified HTTPS client for DuckDuckGo HTML search and safe page reading."""

    def __init__(
        self,
        *,
        timeout: float = 15.0,
        max_results: int = MAX_RESULTS,
        max_fetched_pages: int = MAX_FETCHED_PAGES,
        max_page_excerpt_chars: int = MAX_PAGE_EXCERPT_CHARS,
        httpx_transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.timeout = float(timeout)
        self.max_results = max_results
        self.max_fetched_pages = max_fetched_pages
        self.max_page_excerpt_chars = (
            int(max_page_excerpt_chars)
            if int(max_page_excerpt_chars) > 0
            else MAX_PAGE_EXCERPT_CHARS
        )
        self._httpx_transport = httpx_transport

    async def fetch_page(self, url: str, *, max_chars: int | None = None) -> tuple[str, str]:
        safe_ok, pinned_ip = _resolve_safe_public_url(url)
        if not safe_ok:
            return "", ""
        limit = (
            int(max_chars)
            if max_chars is not None and int(max_chars) > 0
            else self.max_page_excerpt_chars
        )
        cache_key = (url, limit)
        if self._httpx_transport is None:
            cached = _PAGE_CACHE.get(cache_key)
            if cached is not None:
                return cached

        base_headers = {
            "User-Agent": "Mozilla/5.0 (Linux; Android 14) CYHOEDDUSS-NEXUS/1.0",
            "Accept": "text/html,text/plain,application/xhtml+xml",
        }
        current_url = url
        current_pinned = pinned_ip
        raw_text = ""
        content_type = ""
        try:
            async with httpx.AsyncClient(
                verify=create_secure_ssl_context(),
                transport=self._httpx_transport,
                timeout=min(self.timeout, 10.0),
                follow_redirects=False,
                trust_env=False,
            ) as client:
                for hop in range(MAX_REDIRECTS + 1):
                    headers = dict(base_headers)
                    request_url = current_url
                    extensions = {}
                    if self._httpx_transport is None and current_pinned:
                        parsed_u = urlparse(current_url)
                        if parsed_u.scheme in ("http", "https") and parsed_u.hostname:
                            ip_host = f"[{current_pinned}]" if ":" in current_pinned else current_pinned
                            port_part = f":{parsed_u.port}" if parsed_u.port else ""
                            request_url = parsed_u._replace(netloc=f"{ip_host}{port_part}").geturl()
                            headers["Host"] = parsed_u.netloc
                            if parsed_u.scheme == "https":
                                extensions["sni_hostname"] = parsed_u.hostname
                    async with client.stream(
                        "GET", request_url, headers=headers, extensions=extensions
                    ) as response:
                        if response.status_code in _REDIRECT_STATUSES:
                            if hop >= MAX_REDIRECTS:
                                return "", ""
                            location = (response.headers.get("location") or "").strip()
                            if not location:
                                return "", ""
                            next_url = urljoin(current_url, location)
                            safe_next, next_ip = _resolve_safe_public_url(next_url)
                            if not safe_next:
                                return "", ""
                            current_url = next_url
                            current_pinned = next_ip
                            continue
                        if response.status_code != 200:
                            return "", ""
                        content_type = (response.headers.get("content-type") or "").lower()
                        if (
                            content_type
                            and "html" not in content_type
                            and "text/plain" not in content_type
                        ):
                            return "", ""
                        chunks = []
                        total = 0
                        async for chunk in response.aiter_bytes():
                            total += len(chunk)
                            if total > MAX_PAGE_BYTES:
                                break
                            chunks.append(chunk)
                        raw_text = b"".join(chunks).decode("utf-8", errors="replace")
                        break
                else:
                    return "", ""
        except Exception:
            return "", ""

        if "text/plain" in content_type and "html" not in content_type:
            cleaned = " ".join(raw_text.split())[:limit]
            result = (current_url, cleaned)
            if cleaned and self._httpx_transport is None:
                _PAGE_CACHE.set(cache_key, result)
            return result

        title, body = extract_page_text(raw_text, max_chars=limit)
        result = (title or current_url, body)
        if body and self._httpx_transport is None:
            _PAGE_CACHE.set(cache_key, result)
        return result

    async def search(self, query: str) -> tuple[str, tuple[tuple[str, str], ...]]:
        cleaned = re.sub(r"\s+", " ", (query or "").strip())
        if not cleaned:
            raise ProviderError("Query pencarian web tidak boleh kosong.")

        explicit_urls = extract_urls_from_text(
            cleaned, limit=self.max_fetched_pages
        )
        if explicit_urls:
            pages = await asyncio.gather(
                *(self.fetch_page(u) for u in explicit_urls)
            )
            results = []
            for url, (title, body) in zip(explicit_urls, pages):
                results.append(
                    WebSearchResult(
                        title=title or url,
                        url=url,
                        page_excerpt=body or "(Isi halaman tidak dapat dibaca)",
                    )
                )
            context_text = format_search_context(cleaned, results)
            sources = tuple((item.title, item.url) for item in results)
            return context_text, sources

        headers = {
            "User-Agent": "Mozilla/5.0 (Linux; Android 14) CYHOEDDUSS-NEXUS/1.0",
            "Accept": "text/html,application/xhtml+xml",
        }
        try:
            async with httpx.AsyncClient(
                verify=create_secure_ssl_context(),
                transport=self._httpx_transport,
                timeout=self.timeout,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = await client.post(
                    SEARCH_URL,
                    data={"q": cleaned},
                    headers=headers,
                )
        except httpx.TimeoutException:
            raise ProviderError(
                "Pencarian web CYHOEDDUSS melewati batas waktu (timeout)."
            ) from None
        except Exception as exc:
            err_low = str(exc).lower()
            if any(k in err_low for k in ("certificate verify failed", "hostname mismatch", "ssl")):
                raise ProviderError(
                    "Koneksi ke DuckDuckGo diblokir DNS/SSL (sertifikat tidak cocok). "
                    "Aktifkan Private DNS (mis. one.one.one.one atau dns.google) di perangkat."
                ) from None
            raise ProviderError("Pencarian web CYHOEDDUSS gagal.") from None

        if response.status_code != 200:
            raise ProviderError(
                f"Pencarian web CYHOEDDUSS mengembalikan status HTTP {response.status_code}."
            )

        results = parse_duckduckgo_html(
            response.text, max_results=self.max_results
        )
        if results and self.max_fetched_pages > 0:
            top_items = results[: self.max_fetched_pages]
            pages = await asyncio.gather(
                *(self.fetch_page(item.url) for item in top_items)
            )
            enriched = []
            for idx, item in enumerate(results):
                if idx < len(pages):
                    _, body = pages[idx]
                    enriched.append(
                        WebSearchResult(
                            title=item.title,
                            url=item.url,
                            snippet=item.snippet,
                            page_excerpt=body,
                        )
                    )
                else:
                    enriched.append(item)
            results = enriched

        context_text = format_search_context(cleaned, results)
        sources = tuple((item.title, item.url) for item in results)
        return context_text, sources


SUPPORTED_SEARCH_ENGINES = ("auto", "duckduckgo", "tavily", "brave", "serper")
TAVILY_SEARCH_URL = "https://api.tavily.com/search"
BRAVE_SEARCH_URL = "https://api.search.brave.com/res/v1/web/search"
SERPER_SEARCH_URL = "https://google.serper.dev/search"


class TavilyWebSearchClient:
    """HTTPS client for Tavily Search API (AI-agent-optimized results)."""

    def __init__(
        self,
        api_key: str,
        *,
        timeout: float = 15.0,
        max_results: int = MAX_RESULTS,
        httpx_transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.api_key = str(api_key or "").strip()
        self.timeout = float(timeout)
        self.max_results = max_results
        self._httpx_transport = httpx_transport

    async def search(self, query: str) -> tuple[str, tuple[tuple[str, str], ...]]:
        cleaned = re.sub(r"\s+", " ", (query or "").strip())
        if not cleaned:
            raise ProviderError("Query pencarian web tidak boleh kosong.")
        if not self.api_key:
            raise ProviderError("API key Tavily belum diatur di Vault.")

        payload = {
            "api_key": self.api_key,
            "query": cleaned,
            "max_results": self.max_results,
            "include_answer": False,
        }
        try:
            async with httpx.AsyncClient(
                verify=create_secure_ssl_context(),
                transport=self._httpx_transport,
                timeout=self.timeout,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = await client.post(TAVILY_SEARCH_URL, json=payload)
        except httpx.TimeoutException:
            raise ProviderError("Pencarian Tavily melewati batas waktu.") from None
        except Exception:
            raise ProviderError("Pencarian Tavily gagal terhubung.") from None

        if response.status_code != 200:
            raise ProviderError(
                f"Tavily Search mengembalikan status HTTP {response.status_code}."
            )

        data = response.json()
        raw_items = data.get("results") if isinstance(data, dict) else None
        results = []
        for item in (raw_items or [])[: self.max_results]:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            if not url:
                continue
            results.append(
                WebSearchResult(
                    title=str(item.get("title") or url).strip(),
                    url=url,
                    snippet=str(item.get("content") or "").strip(),
                )
            )
        context_text = format_search_context(cleaned, results)
        sources = tuple((item.title, item.url) for item in results)
        return context_text, sources


class BraveWebSearchClient:
    """HTTPS client for Brave Search API."""

    def __init__(
        self,
        api_key: str,
        *,
        timeout: float = 15.0,
        max_results: int = MAX_RESULTS,
        httpx_transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.api_key = str(api_key or "").strip()
        self.timeout = float(timeout)
        self.max_results = max_results
        self._httpx_transport = httpx_transport

    async def search(self, query: str) -> tuple[str, tuple[tuple[str, str], ...]]:
        cleaned = re.sub(r"\s+", " ", (query or "").strip())
        if not cleaned:
            raise ProviderError("Query pencarian web tidak boleh kosong.")
        if not self.api_key:
            raise ProviderError("API key Brave Search belum diatur di Vault.")

        headers = {
            "Accept": "application/json",
            "X-Subscription-Token": self.api_key,
        }
        try:
            async with httpx.AsyncClient(
                verify=create_secure_ssl_context(),
                transport=self._httpx_transport,
                timeout=self.timeout,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = await client.get(
                    BRAVE_SEARCH_URL,
                    params={"q": cleaned, "count": self.max_results},
                    headers=headers,
                )
        except httpx.TimeoutException:
            raise ProviderError("Pencarian Brave melewati batas waktu.") from None
        except Exception:
            raise ProviderError("Pencarian Brave gagal terhubung.") from None

        if response.status_code != 200:
            raise ProviderError(
                f"Brave Search mengembalikan status HTTP {response.status_code}."
            )

        data = response.json()
        web_items = (
            data.get("web", {}).get("results")
            if isinstance(data, dict) and isinstance(data.get("web"), dict)
            else None
        )
        results = []
        for item in (web_items or [])[: self.max_results]:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            if not url:
                continue
            results.append(
                WebSearchResult(
                    title=str(item.get("title") or url).strip(),
                    url=url,
                    snippet=str(item.get("description") or "").strip(),
                )
            )
        context_text = format_search_context(cleaned, results)
        sources = tuple((item.title, item.url) for item in results)
        return context_text, sources


class SerperWebSearchClient:
    """HTTPS client for Serper.dev (Google Search JSON API)."""

    def __init__(
        self,
        api_key: str,
        *,
        timeout: float = 15.0,
        max_results: int = MAX_RESULTS,
        httpx_transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.api_key = str(api_key or "").strip()
        self.timeout = float(timeout)
        self.max_results = max_results
        self._httpx_transport = httpx_transport

    async def search(self, query: str) -> tuple[str, tuple[tuple[str, str], ...]]:
        cleaned = re.sub(r"\s+", " ", (query or "").strip())
        if not cleaned:
            raise ProviderError("Query pencarian web tidak boleh kosong.")
        if not self.api_key:
            raise ProviderError("API key Serper belum diatur di Vault.")

        headers = {
            "X-API-KEY": self.api_key,
            "Content-Type": "application/json",
        }
        payload = {"q": cleaned, "num": self.max_results}
        try:
            async with httpx.AsyncClient(
                verify=create_secure_ssl_context(),
                transport=self._httpx_transport,
                timeout=self.timeout,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = await client.post(
                    SERPER_SEARCH_URL,
                    json=payload,
                    headers=headers,
                )
        except httpx.TimeoutException:
            raise ProviderError("Pencarian Serper melewati batas waktu.") from None
        except Exception:
            raise ProviderError("Pencarian Serper gagal terhubung.") from None

        if response.status_code != 200:
            raise ProviderError(
                f"Serper Search mengembalikan status HTTP {response.status_code}."
            )

        data = response.json()
        organic = data.get("organic") if isinstance(data, dict) else None
        results = []
        for item in (organic or [])[: self.max_results]:
            if not isinstance(item, dict):
                continue
            url = str(item.get("link") or "").strip()
            if not url:
                continue
            results.append(
                WebSearchResult(
                    title=str(item.get("title") or url).strip(),
                    url=url,
                    snippet=str(item.get("snippet") or "").strip(),
                )
            )
        context_text = format_search_context(cleaned, results)
        sources = tuple((item.title, item.url) for item in results)
        return context_text, sources


class MultiWebSearchClient:
    """Try the preferred search engine first, then fall back cleanly."""

    def __init__(
        self,
        *,
        primary: str = "auto",
        api_keys: dict[str, str] | None = None,
        timeout: float = 15.0,
        max_results: int = MAX_RESULTS,
        max_fetched_pages: int = MAX_FETCHED_PAGES,
        max_page_excerpt_chars: int = MAX_PAGE_EXCERPT_CHARS,
        httpx_transport: httpx.AsyncBaseTransport | None = None,
        clients: dict[str, object] | None = None,
    ):
        norm = str(primary or "auto").strip().lower()
        self.primary = norm if norm in SUPPORTED_SEARCH_ENGINES else "auto"
        self.api_keys = {
            str(k).lower(): str(v).strip()
            for k, v in (api_keys or {}).items()
            if str(v or "").strip()
        }
        self.timeout = float(timeout)
        self.max_results = max_results
        self.max_fetched_pages = max_fetched_pages
        self.max_page_excerpt_chars = (
            int(max_page_excerpt_chars)
            if int(max_page_excerpt_chars) > 0
            else MAX_PAGE_EXCERPT_CHARS
        )
        self._httpx_transport = httpx_transport
        self._clients = dict(clients or {})
        self.last_engine: str | None = None
        self._page_reader = self._clients.get("duckduckgo") or DuckDuckGoWebSearchClient(
            timeout=self.timeout,
            max_results=self.max_results,
            max_fetched_pages=self.max_fetched_pages,
            max_page_excerpt_chars=self.max_page_excerpt_chars,
            httpx_transport=self._httpx_transport,
        )

    def _build_engine_client(self, engine: str):
        if engine in self._clients:
            return self._clients[engine]
        if engine == "duckduckgo":
            return self._page_reader
        key = self.api_keys.get(engine, "")
        if not key:
            return None
        if engine == "tavily":
            return TavilyWebSearchClient(
                key,
                timeout=self.timeout,
                max_results=self.max_results,
                httpx_transport=self._httpx_transport,
            )
        if engine == "brave":
            return BraveWebSearchClient(
                key,
                timeout=self.timeout,
                max_results=self.max_results,
                httpx_transport=self._httpx_transport,
            )
        if engine == "serper":
            return SerperWebSearchClient(
                key,
                timeout=self.timeout,
                max_results=self.max_results,
                httpx_transport=self._httpx_transport,
            )
        return None

    def engine_order(self) -> list[str]:
        all_order = ["duckduckgo", "tavily", "brave", "serper"]
        if self.primary == "auto":
            ordered = all_order
        else:
            ordered = [self.primary] + [e for e in all_order if e != self.primary]
        return [
            eng
            for eng in ordered
            if eng == "duckduckgo" or eng in self._clients or self.api_keys.get(eng)
        ]

    async def fetch_page(self, url: str, *, max_chars: int | None = None) -> tuple[str, str]:
        if max_chars is not None:
            return await self._page_reader.fetch_page(url, max_chars=max_chars)
        return await self._page_reader.fetch_page(url)

    async def search(self, query: str) -> tuple[str, tuple[tuple[str, str], ...]]:
        norm_q = " ".join((query or "").strip().lower().split())
        order = self.engine_order()
        cache_key = (self.primary, norm_q)
        if norm_q and self._httpx_transport is None and not self._clients:
            cached = _SEARCH_CACHE.get(cache_key)
            if cached is not None:
                cached_eng, cached_context, cached_sources = cached
                self.last_engine = cached_eng
                return cached_context, cached_sources
        errors = []
        for eng in order:
            client = self._build_engine_client(eng)
            if client is None:
                continue
            try:
                context, sources = await client.search(query)
                if sources or context:
                    self.last_engine = eng
                    if norm_q and self._httpx_transport is None and not self._clients:
                        _SEARCH_CACHE.set(cache_key, (eng, context, sources))
                    return context, sources
            except Exception as exc:
                errors.append(f"{eng}: {exc}")
        if errors:
            raise ProviderError(
                "Semua mesin pencari gagal (" + " | ".join(errors) + ")."
            )
        raise ProviderError("Tidak ada mesin pencari yang tersedia.")
