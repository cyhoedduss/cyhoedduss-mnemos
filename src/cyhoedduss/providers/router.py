from ..errors import ProviderNotFoundError
from .registry import ProviderRegistry


class ProviderRouter:
    """Resolve requests to an explicitly selected provider."""

    def __init__(self, registry: ProviderRegistry):
        if not isinstance(registry, ProviderRegistry):
            raise TypeError("A valid ProviderRegistry is required.")

        self.registry = registry

    def resolve(self, provider_id: str | None = None):
        target = provider_id

        if target is None:
            raise ProviderNotFoundError(
                "No provider selected."
            )

        adapter = self.registry.get(target)
        return adapter.provider_id.strip().lower(), adapter
