import re

from ..errors import (
    ProviderError,
    ProviderNotFoundError,
    ValidationError,
)


class ProviderRegistry:
    """Central registry for AI provider adapters."""

    def __init__(self):
        self._providers = {}

    @staticmethod
    def _normalize_id(provider_id):
        if not isinstance(provider_id, str):
            raise ValidationError("Invalid provider identifier.")

        provider_id = provider_id.strip().lower()

        if not re.fullmatch(r"[a-z0-9_.-]{1,64}", provider_id):
            raise ValidationError("Invalid provider identifier.")

        return provider_id

    def register(self, adapter):
        if not callable(getattr(adapter, "send", None)):
            raise ValidationError("Provider adapter must implement send().")

        provider_id = self._normalize_id(
            getattr(adapter, "provider_id", None)
        )

        if provider_id in self._providers:
            raise ProviderError("Provider is already registered.")

        self._providers[provider_id] = adapter
        return adapter

    def get(self, provider_id):
        provider_id = self._normalize_id(provider_id)

        try:
            return self._providers[provider_id]
        except KeyError:
            raise ProviderNotFoundError(
                "Requested provider is not registered."
            ) from None

    def unregister(self, provider_id):
        provider_id = self._normalize_id(provider_id)
        adapter = self.get(provider_id)
        del self._providers[provider_id]
        return adapter

    def list_all(self):
        return list(self._providers.keys())

    def __len__(self):
        return len(self._providers)
