import asyncio
import ssl

import httpx
import pytest

from cyhoedduss.errors import ProviderError, ProviderHTTPError
from cyhoedduss.providers.transport import (
    GeminiHTTPTransport,
    GroqHTTPTransport,
    ZaiHTTPTransport,
    OpenRouterHTTPTransport,
    create_secure_ssl_context,
)


CASES = [
    pytest.param(
        lambda mock: GeminiHTTPTransport(httpx_transport=mock),
        lambda t: t.generate_content("gemini-test", {}, "test-secret"),
        id="gemini",
    ),
    pytest.param(
        lambda mock: GroqHTTPTransport(httpx_transport=mock),
        lambda t: t.create_chat_completion(
            {"model": "test-model", "messages": []}, "test-secret"
        ),
        id="groq",
    ),
    pytest.param(
        lambda mock: ZaiHTTPTransport(httpx_transport=mock),
        lambda t: t.create_chat_completion(
            {"model": "test-model", "messages": []}, "test-secret"
        ),
        id="zai",
    ),
    pytest.param(
        lambda mock: OpenRouterHTTPTransport(httpx_transport=mock),
        lambda t: t.create_chat_completion(
            {"model": "test-model", "messages": []}, "test-secret"
        ),
        id="openrouter",
    ),
]


@pytest.mark.parametrize(
    "factory,invoke",
    [CASES[0], CASES[1], CASES[2]],
)
@pytest.mark.parametrize("status_code", [401, 404, 429, 503])
def test_provider_transports_preserve_http_status(factory, invoke, status_code):
    async def handler(request):
        return httpx.Response(status_code, content=b'{"error":"private"}')

    transport = factory(httpx.MockTransport(handler))
    with pytest.raises(ProviderHTTPError) as captured:
        asyncio.run(invoke(transport))

    assert captured.value.status_code == status_code
    assert "private" not in str(captured.value)


@pytest.mark.parametrize("factory,invoke", CASES)
def test_transport_rejects_malformed_json(factory, invoke):
    async def handler(request):
        return httpx.Response(200, content=b"{broken-json")

    transport = factory(httpx.MockTransport(handler))
    with pytest.raises(ProviderError, match="invalid JSON"):
        asyncio.run(invoke(transport))


class FailingStream(httpx.AsyncByteStream):
    def __init__(self, error):
        self.error = error

    async def __aiter__(self):
        yield b'{"partial":'
        raise self.error

    async def aclose(self):
        pass


@pytest.mark.parametrize("factory,invoke", CASES)
@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.ReadTimeout("simulated timeout"), id="timeout"),
        pytest.param(httpx.ReadError("simulated disconnect"), id="disconnect"),
    ],
)
def test_transport_sanitizes_stream_failures(factory, invoke, failure):
    async def handler(request):
        return httpx.Response(200, stream=FailingStream(failure))

    transport = factory(httpx.MockTransport(handler))
    with pytest.raises(ProviderError, match="transport request failed|network error"):
        asyncio.run(invoke(transport))


def test_secure_tls_context_requires_verified_tls_12_or_newer():
    context = create_secure_ssl_context()

    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
