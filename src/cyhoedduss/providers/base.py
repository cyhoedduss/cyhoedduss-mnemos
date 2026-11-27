from abc import ABC, abstractmethod
from collections.abc import Callable

from ..models import ProviderRequest, ProviderResponse


class ProviderAdapter(ABC):
    """Standard interface for provider-specific adapters."""

    provider_id: str

    requires_credentials = False

    @abstractmethod
    async def send(
        self, request: ProviderRequest
    ) -> ProviderResponse:
        """Send a request using the provider's official API."""
        raise NotImplementedError

    async def stream(
        self,
        request: ProviderRequest,
        on_chunk: Callable[[str], None],
    ) -> ProviderResponse:
        """Compatibility fallback: deliver a regular response as one chunk."""
        response = await self.send(request)
        on_chunk(response.content)
        return response

    async def stream_authenticated(
        self,
        request: ProviderRequest,
        credential: str,
        on_chunk: Callable[[str], None],
    ) -> ProviderResponse:
        """Compatibility fallback for authenticated providers."""
        response = await self.send_authenticated(request, credential)
        on_chunk(response.content)
        return response

    async def send_authenticated(
        self,
        request: ProviderRequest,
        credential: str,
    ) -> ProviderResponse:
        """Send a request with a transient provider credential.

        Authenticated adapters must override this method and must not
        retain the credential after the call.
        """
        from ..errors import ProviderError

        raise ProviderError(
            "This provider does not support authenticated requests."
        )
