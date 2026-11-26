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
        if self.requires_credentials is True:
            raise ProviderError(
                "This provider requires authenticated requests."
            )
        return await self._send_compatible(request, None)

    async def send_authenticated(
        self,
        request: ProviderRequest,
        credential: str,
    ) -> ProviderResponse:
        if self.requires_credentials is not True:
            raise ProviderError(
                "Provider authentication is not enabled."
            )

        if not isinstance(credential, str) or not credential:
            raise ProviderError("Provider credential is unavailable.")

        return await self._send_compatible(request, credential)

    async def _send_compatible(
        self,
        request: ProviderRequest,
        credential: str | None,
    ) -> ProviderResponse:
        if not isinstance(request, ProviderRequest):
            raise ValidationError("Invalid provider request.")

        request.validate()

        try:
            provider_payload = self.compatibility.encode_request(request)

            if not isinstance(provider_payload, Mapping):
                raise ProviderError("Invalid translated request.")

            payload = dict(provider_payload)

            if credential is None:
                response_payload = await self._send_payload(payload)
            else:
                response_payload = await self._send_authenticated_payload(
                    payload,
                    credential,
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

    async def _send_authenticated_payload(
        self,
        payload: dict[str, Any],
        credential: str,
    ) -> Mapping[str, Any]:
        raise ProviderError(
            "Authenticated transport is not implemented for this provider."
        )

    @abstractmethod
    async def _send_payload(
        self,
        payload: dict[str, Any],
    ) -> Mapping[str, Any]:
        """Send provider-specific payload through its transport."""
        raise NotImplementedError
