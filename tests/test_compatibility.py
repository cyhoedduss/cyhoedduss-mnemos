import pytest

from cyhoedduss.errors import ProviderError, ValidationError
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

    with pytest.raises(ValidationError):
        asyncio.run(adapter.send("invalid"))


def test_mutated_request_rejected_before_transport():
    import asyncio

    adapter = FakeAdapter()
    request = ProviderRequest("Hello", "test-model")

    # Simulate mutation that bypasses the frozen dataclass.
    object.__setattr__(request, "message", " ")

    with pytest.raises(ValidationError):
        asyncio.run(adapter.send(request))

    assert adapter.received_payload is None


def test_mutated_persona_instruction_rejected_before_transport():
    import asyncio

    adapter = FakeAdapter()
    request = ProviderRequest("Hello", "test-model")

    object.__setattr__(request, "persona_instruction", "Invalid\x00instruction")

    with pytest.raises(ValidationError):
        asyncio.run(adapter.send(request))

    assert adapter.received_payload is None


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

def test_translator_receives_contexts_separately():
    import asyncio

    class RecordingCompatibility(FakeCompatibility):
        received_contexts = None

        def encode_request(self, request):
            self.received_contexts = (
                request.system_instruction,
                request.persona_instruction,
                request.memory_context,
            )
            return super().encode_request(request)

    compatibility = RecordingCompatibility()
    adapter = FakeAdapter(compatibility)
    request = ProviderRequest(
        message="Hello",
        model="test-model",
        system_instruction="User system instruction",
        persona_instruction="Persona instruction",
        memory_context=("Memory context item",),
    )

    asyncio.run(adapter.send(request))

    assert compatibility.received_contexts == (
        "User system instruction",
        "Persona instruction",
        ("Memory context item",),
    )


class AuthenticatedFakeAdapter(FakeAdapter):
    requires_credentials = True

    def __init__(self):
        super().__init__()
        self.authenticated_call = None

    async def _send_authenticated_payload(self, payload, credential):
        self.authenticated_call = (payload, credential)
        return {"answer": "Authenticated response"}


def test_authenticated_transport_receives_credential_separately():
    import asyncio

    adapter = AuthenticatedFakeAdapter()
    request = ProviderRequest("Hello", "test-model")
    secret = "test-secret-credential"

    response = asyncio.run(adapter.send_authenticated(request, secret))

    assert response.content == "Authenticated response"
    assert adapter.authenticated_call == (
        {"prompt": "Hello", "model_name": "test-model"},
        secret,
    )
    payload, received_credential = adapter.authenticated_call
    assert received_credential == secret
    assert secret not in repr(payload)
    assert secret not in repr(request)


def test_authenticated_adapter_rejects_ordinary_send():
    import asyncio

    adapter = AuthenticatedFakeAdapter()

    with pytest.raises(ProviderError):
        asyncio.run(adapter.send(ProviderRequest("Hello", "test-model")))

    assert adapter.authenticated_call is None


def test_unauthenticated_adapter_rejects_authenticated_send():
    import asyncio

    adapter = FakeAdapter()

    with pytest.raises(ProviderError):
        asyncio.run(
            adapter.send_authenticated(
                ProviderRequest("Hello", "test-model"),
                "test-secret",
            )
        )

    assert adapter.received_payload is None


@pytest.mark.parametrize("credential", ["", None, 123])
def test_authenticated_adapter_rejects_invalid_credential(credential):
    import asyncio

    adapter = AuthenticatedFakeAdapter()

    with pytest.raises(ProviderError):
        asyncio.run(
            adapter.send_authenticated(
                ProviderRequest("Hello", "test-model"),
                credential,
            )
        )

    assert adapter.authenticated_call is None


def test_authenticated_transport_error_is_sanitized():
    import asyncio

    class BrokenAuthenticatedAdapter(AuthenticatedFakeAdapter):
        async def _send_authenticated_payload(self, payload, credential):
            raise RuntimeError(f"Transport failed: {credential}")

    adapter = BrokenAuthenticatedAdapter()
    secret = "sensitive-test-credential"

    with pytest.raises(ProviderError) as error:
        asyncio.run(
            adapter.send_authenticated(
                ProviderRequest("Hello", "test-model"),
                secret,
            )
        )

    assert secret not in str(error.value)
