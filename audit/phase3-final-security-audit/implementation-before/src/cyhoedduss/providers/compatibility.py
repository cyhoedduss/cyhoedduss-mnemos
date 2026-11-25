from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any

from ..models import ProviderRequest, ProviderResponse


class ProviderCompatibility(ABC):
    """Translate CYHOEDDUSS data into provider-specific formats."""

    @abstractmethod
    def encode_request(
        self,
        request: ProviderRequest,
    ) -> Mapping[str, Any]:
        """Convert an internal request into a provider payload."""
        raise NotImplementedError

    @abstractmethod
    def decode_response(
        self,
        payload: Mapping[str, Any],
        request: ProviderRequest,
    ) -> ProviderResponse:
        """Convert a provider response into the internal format."""
        raise NotImplementedError
