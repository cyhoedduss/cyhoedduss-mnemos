from abc import ABC, abstractmethod

from ..models import ProviderRequest, ProviderResponse


class ProviderAdapter(ABC):
    """Standard interface for provider-specific adapters."""

    provider_id: str

    @abstractmethod
    async def send(
        self, request: ProviderRequest
    ) -> ProviderResponse:
        """Send a request using the provider's official API."""
        raise NotImplementedError
