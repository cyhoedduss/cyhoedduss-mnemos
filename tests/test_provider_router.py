import pytest

from cyhoedduss.providers.registry import ProviderRegistry
from cyhoedduss.providers.router import ProviderRouter
from cyhoedduss.errors import ProviderNotFoundError


class FakeProvider:
    def __init__(self, provider_id):
        self.provider_id = provider_id

    async def send(self, request):
        return None


@pytest.fixture
def setup_router():
    registry = ProviderRegistry()
    registry.register(FakeProvider("provider-a"))
    registry.register(FakeProvider("provider-b"))

    return registry, ProviderRouter(registry)


def test_resolve_explicit_provider(setup_router):
    registry, router = setup_router

    provider_id, adapter = router.resolve("provider-a")

    assert provider_id == "provider-a"
    assert adapter is registry.get("provider-a")


def test_resolve_normalizes_provider_id(setup_router):
    registry, router = setup_router

    provider_id, adapter = router.resolve(" PROVIDER-A ")

    assert provider_id == "provider-a"
    assert adapter is registry.get("provider-a")


def test_default_provider_starts_empty(setup_router):
    _, router = setup_router

    assert router.default_provider is None


def test_set_default_provider(setup_router):
    _, router = setup_router

    assert router.set_default("provider-a") == "provider-a"
    assert router.default_provider == "provider-a"


def test_resolve_uses_default_provider(setup_router):
    registry, router = setup_router
    router.set_default("provider-b")

    provider_id, adapter = router.resolve()

    assert provider_id == "provider-b"
    assert adapter is registry.get("provider-b")


def test_explicit_provider_overrides_default(setup_router):
    _, router = setup_router
    router.set_default("provider-a")

    provider_id, _ = router.resolve("provider-b")

    assert provider_id == "provider-b"


def test_missing_provider_rejected(setup_router):
    _, router = setup_router

    with pytest.raises(ProviderNotFoundError):
        router.resolve()


def test_unknown_provider_rejected(setup_router):
    _, router = setup_router

    with pytest.raises(ProviderNotFoundError):
        router.resolve("unknown")


def test_clear_default_provider(setup_router):
    _, router = setup_router
    router.set_default("provider-a")

    router.clear_default()

    assert router.default_provider is None


def test_invalid_default_provider_rejected(setup_router):
    _, router = setup_router

    with pytest.raises(ProviderNotFoundError):
        router.set_default("unknown")
