import re
from collections.abc import Mapping
from abc import abstractmethod
from typing import Any

from ..errors import ProviderError, ValidationError
from ..models import ProviderRequest, ProviderResponse
from .base import ProviderAdapter
from .compatibility import ProviderCompatibility


class CompatibleProviderAdapter(ProviderAdapter):
    """Base adapter separating API transport from format translation."""

    def __init__(
        self,
        provider_id: str,
        compatibility: ProviderCompatibility,
    ):
        if (
            not isinstance(provider_id, str)
            or not re.fullmatch(
                r"[A-Za-z0-9_.-]{1,64}",
                provider_id,
            )
        ):
            raise ValidationError("Invalid provider identifier.")

        if not isinstance(compatibility, ProviderCompatibility):
            raise ValidationError("Invalid compatibility translator.")

        self.provider_id = provider_id.lower()
        self.compatibility = compatibility

    async def send(self, request: ProviderRequest) -> ProviderResponse:
        if not isinstance(request, ProviderRequest):
            raise ValidationError("Invalid provider request.")

        # Revalidate at the adapter boundary before translation or transport.
        # Keep validation errors distinct from communication failures.
        request.validate()

        try:
            provider_payload = self.compatibility.encode_request(request)

            if not isinstance(provider_payload, Mapping):
                raise ProviderError("Invalid translated request.")

            response_payload = await self._send_payload(
                dict(provider_payload)
            )

            if not isinstance(response_payload, Mapping):
                raise ProviderError("Invalid provider payload.")

            response = self.compatibility.decode_response(
                response_payload,
                request,
            )

            if not isinstance(response, ProviderResponse):
                raise ProviderError("Invalid normalized response.")

            if response.provider.strip().lower() != self.provider_id:
                raise ProviderError("Provider identity mismatch.")

            return response

        except Exception:
            raise ProviderError(
                f"Communication with provider '{self.provider_id}' failed."
            ) from None

    @abstractmethod
    async def _send_payload(
        self,
        payload: dict[str, Any],
    ) -> Mapping[str, Any]:
        """Send provider-specific payload through its transport."""
        raise NotImplementedError
