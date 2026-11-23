import pytest

from cyhoedduss.errors import ProviderError
from cyhoedduss.models import ProviderRequest, ProviderResponse
from cyhoedduss.providers.compatibility import ProviderCompatibility
from cyhoedduss.providers.compatible import CompatibleProviderAdapter


class FakeCompatibility(ProviderCompatibility):
    def encode_request(self, request):
        return {
            "prompt": request.message,
            "model_name": request.model,
        }

    def decode_response(self, payload, request):
        return ProviderResponse(
            provider="fake",
            model=request.model,
            content=payload["answer"],
        )


class FakeAdapter(CompatibleProviderAdapter):
    def __init__(self, compatibility=None):
        super().__init__(
            "fake",
            compatibility or FakeCompatibility(),
        )
        self.received_payload = None

    async def _send_payload(self, payload):
        self.received_payload = payload
        return {"answer": "Hello from fake provider"}


def test_request_translation():
    adapter = FakeAdapter()
    request = ProviderRequest("Hello", "test-model")

    import asyncio
    asyncio.run(adapter.send(request))

    assert adapter.received_payload == {
        "prompt": "Hello",
        "model_name": "test-model",
    }


def test_response_normalization():
    import asyncio

    adapter = FakeAdapter()
    response = asyncio.run(
        adapter.send(ProviderRequest("Hello", "test-model"))
    )

    assert response.provider == "fake"
    assert response.model == "test-model"
    assert response.content == "Hello from fake provider"


def test_provider_id_normalized():
    adapter = FakeAdapter()
    assert adapter.provider_id == "fake"


def test_invalid_request_rejected():
    import asyncio

    adapter = FakeAdapter()

    with pytest.raises(Exception):
        asyncio.run(adapter.send("invalid"))


def test_invalid_translated_request_rejected():
    import asyncio

    class InvalidCompatibility(FakeCompatibility):
        def encode_request(self, request):
            return "not a mapping"

    adapter = FakeAdapter(InvalidCompatibility())

    with pytest.raises(ProviderError):
        asyncio.run(
            adapter.send(ProviderRequest("Hello", "model"))
        )


def test_invalid_provider_response_rejected():
    import asyncio

    class InvalidAdapter(FakeAdapter):
        async def _send_payload(self, payload):
            return "not a mapping"

    adapter = InvalidAdapter()

    with pytest.raises(ProviderError):
        asyncio.run(
            adapter.send(ProviderRequest("Hello", "model"))
        )


def test_invalid_normalized_response_rejected():
    import asyncio

    class InvalidCompatibility(FakeCompatibility):
        def decode_response(self, payload, request):
            return "invalid response"

    adapter = FakeAdapter(InvalidCompatibility())

    with pytest.raises(ProviderError):
        asyncio.run(
            adapter.send(ProviderRequest("Hello", "model"))
        )


def test_provider_identity_mismatch_rejected():
    import asyncio

    class WrongIdentity(FakeCompatibility):
        def decode_response(self, payload, request):
            return ProviderResponse(
                provider="other",
                model=request.model,
                content="Unexpected",
            )

    adapter = FakeAdapter(WrongIdentity())

    with pytest.raises(ProviderError):
        asyncio.run(
            adapter.send(ProviderRequest("Hello", "model"))
        )


def test_transport_error_is_sanitized():
    import asyncio

    class BrokenAdapter(FakeAdapter):
        async def _send_payload(self, payload):
            raise RuntimeError("Sensitive API credentials")

    adapter = BrokenAdapter()

    with pytest.raises(ProviderError) as error:
        asyncio.run(
            adapter.send(ProviderRequest("Hello", "model"))
        )

    assert "Sensitive API credentials" not in str(error.value)
