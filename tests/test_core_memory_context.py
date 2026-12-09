import asyncio

from cyhoedduss.core import CoreEngine
from cyhoedduss.models import ProviderRequest, ProviderResponse


class CaptureAdapter:
    provider_id = "capture"
    requires_credentials = False

    def __init__(self):
        self.request = None

    async def send(self, request):
        self.request = request
        return ProviderResponse(
            provider=self.provider_id,
            model=request.model,
            content="OK",
        )


def run_request(allowed):
    engine = CoreEngine()
    adapter = CaptureAdapter()
    engine.register_provider(adapter)
    engine.permission_manager.set_permission(
        adapter.provider_id, "memory", allowed
    )
    request = ProviderRequest(
        message="Reply with OK.",
        model="test-model",
        system_instruction="Caller instruction.",
        memory_context="Private approved memory.",
    )
    asyncio.run(engine.send(adapter.provider_id, request))
    return adapter.request


def test_memory_context_is_removed_when_permission_is_off():
    request = run_request(False)
    assert request.memory_context is None
    assert request.system_instruction == "Caller instruction."


def test_memory_context_is_injected_only_when_permission_is_on():
    request = run_request(True)
    assert request.memory_context is None
    assert "Private approved memory." in request.system_instruction
    assert "Caller instruction." in request.system_instruction


def test_memory_context_validation_rejects_non_text():
    from cyhoedduss.errors import ValidationError
    import pytest

    with pytest.raises(ValidationError):
        ProviderRequest(
            message="Hello",
            model="test-model",
            memory_context=123,
        )
