import pytest

from cyhoedduss.providers.registry import ProviderRegistry
from cyhoedduss.errors import (
    ProviderError,
    ProviderNotFoundError,
    ValidationError,
)


class FakeProvider:
    def __init__(self, provider_id="test-provider"):
        self.provider_id = provider_id

    async def send(self, request):
        return None


@pytest.fixture
def registry():
    return ProviderRegistry()


def test_register_provider(registry):
    provider = FakeProvider()
    registry.register(provider)

    assert registry.get("test-provider") is provider


def test_duplicate_provider_rejected(registry):
    registry.register(FakeProvider())

    with pytest.raises(ProviderError):
        registry.register(FakeProvider())


def test_invalid_provider_id_rejected(registry):
    with pytest.raises(ValidationError):
        registry.register(FakeProvider("../invalid"))


def test_missing_send_method_rejected(registry):
    class InvalidProvider:
        provider_id = "invalid"

    with pytest.raises(ValidationError):
        registry.register(InvalidProvider())


def test_get_missing_provider(registry):
    with pytest.raises(ProviderNotFoundError):
        registry.get("missing")


def test_unregister_provider(registry):
    provider = FakeProvider()
    registry.register(provider)

    removed = registry.unregister("test-provider")

    assert removed is provider
    assert len(registry) == 0


def test_list_providers(registry):
    registry.register(FakeProvider("provider-a"))
    registry.register(FakeProvider("provider-b"))

    assert registry.list_all() == ["provider-a", "provider-b"]


def test_unregister_missing_provider(registry):
    with pytest.raises(ProviderNotFoundError):
        registry.unregister("missing")


def test_registry_starts_empty(registry):
    assert registry.list_all() == []
    assert len(registry) == 0
