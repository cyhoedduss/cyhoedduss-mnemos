from ..errors import ProviderNotFoundError
from .registry import ProviderRegistry


class ProviderRouter:
    """Resolve requests to an explicitly selected or default provider."""

    def __init__(self, registry: ProviderRegistry):
        if not isinstance(registry, ProviderRegistry):
            raise TypeError("A valid ProviderRegistry is required.")

        self.registry = registry
        self._default_provider = None

    @property
    def default_provider(self):
        return self._default_provider

    def set_default(self, provider_id: str) -> str:
        adapter = self.registry.get(provider_id)
        normalized_id = adapter.provider_id.strip().lower()

        self._default_provider = normalized_id
        return normalized_id

    def clear_default(self) -> None:
        self._default_provider = None

    def resolve(self, provider_id: str | None = None):
        target = provider_id if provider_id is not None else self._default_provider

        if target is None:
            raise ProviderNotFoundError(
                "No provider selected and no default provider configured."
            )

        adapter = self.registry.get(target)
        return adapter.provider_id.strip().lower(), adapter
