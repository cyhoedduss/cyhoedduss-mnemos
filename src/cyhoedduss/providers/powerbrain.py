"""Native PowerBrain provider adapter (no tgpt dependency, no credentials, no tools)."""

import json
from collections.abc import Mapping
from typing import Any

import httpx

from ..errors import ProviderError, ProviderHTTPError
from ..models import ProviderRequest, ProviderResponse
from .base import ProviderAdapter
from .transport import create_secure_ssl_context


class PowerBrainProviderAdapter(ProviderAdapter):
    """Direct HTTPS adapter for the PowerBrain public chat endpoint."""

    provider_id = "powerbrain"
    requires_credentials = False
    BASE_URL = "https://powerbrainai.com/app/backend/api/api.php"
    SUPPORTED_MODELS = ("gpt-5",)
    SECRET_TOKEN = "AIChatPowerBrain123@2024"
    ACTION = "send_message"
    USER_AGENT = "Dart/3.5 (dart:io)"
    MAX_RESPONSE_BYTES = 1_000_000

    def __init__(
        self,
        *,
        timeout: float = 90,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
        httpx_transport: httpx.AsyncBaseTransport | None = None,
    ):
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not 1 <= timeout <= 180
        ):
            raise ProviderError("Invalid PowerBrain timeout.")
        if (
            isinstance(max_response_bytes, bool)
            or not isinstance(max_response_bytes, int)
            or not 1 <= max_response_bytes <= 10_000_000
        ):
            raise ProviderError("Invalid PowerBrain response limit.")
        if httpx_transport is not None and not isinstance(
            httpx_transport, httpx.AsyncBaseTransport
        ):
            raise ProviderError("Invalid HTTP transport.")

        self.timeout_seconds = float(timeout)
        self.max_response_bytes = max_response_bytes
        self._httpx_transport = httpx_transport

    def _build_payload(self, request: ProviderRequest) -> dict[str, Any]:
        messages: list[dict[str, str]] = []

        system_parts: list[str] = []
        if request.system_instruction:
            system_parts.append(
                "[CYHOEDDUSS SYSTEM INSTRUCTION]\n" + request.system_instruction
            )
        if request.persona_instruction:
            system_parts.append(
                "[CYHOEDDUSS PERSONA INSTRUCTION]\n" + request.persona_instruction
            )
        if system_parts:
            messages.append({
                "role": "system",
                "content": "\n\n".join(system_parts),
            })

        messages.append({
            "role": "user",
            "content": request.message,
        })

        return {
            "model": request.model,
            "messages": messages,
            "secret_token": self.SECRET_TOKEN,
            "action": self.ACTION,
        }

    async def send(self, request: ProviderRequest) -> ProviderResponse:
        if not isinstance(request, ProviderRequest):
            raise ProviderError("Invalid provider request.")
        request.validate()

        if request.model not in self.SUPPORTED_MODELS:
            raise ProviderError("PowerBrain hanya mendukung model gpt-5.")

        payload = self._build_payload(request)
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": self.USER_AGENT,
        }

        try:
            async with httpx.AsyncClient(
                verify=create_secure_ssl_context(),
                transport=self._httpx_transport,
                timeout=self.timeout_seconds,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                async with client.stream(
                    "POST",
                    self.BASE_URL,
                    headers=headers,
                    json=payload,
                ) as response:
                    if not 200 <= response.status_code < 300:
                        raise ProviderHTTPError(
                            f"PowerBrain mengembalikan status HTTP {response.status_code}.",
                            response.status_code,
                        )

                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > self.max_response_bytes:
                            raise ProviderError(
                                "Respons PowerBrain melebihi batas ukuran."
                            )
                        chunks.append(chunk)

                    try:
                        decoded = json.loads(b"".join(chunks))
                    except (ValueError, UnicodeError):
                        raise ProviderError(
                            "PowerBrain mengembalikan JSON tidak valid."
                        ) from None

        except ProviderError:
            raise
        except httpx.TimeoutException:
            raise ProviderError(
                "Permintaan PowerBrain melewati batas waktu."
            ) from None
        except httpx.TransportError as exc:
            raise ProviderError(
                f"PowerBrain network error ({type(exc).__name__}): koneksi gagal."
            ) from None
        except Exception as exc:
            raise ProviderError(
                f"Permintaan PowerBrain gagal ({type(exc).__name__})."
            ) from None

        if not isinstance(decoded, Mapping):
            raise ProviderError("PowerBrain mengembalikan format respons tidak valid.")

        raw_data = decoded.get("data")
        if not isinstance(raw_data, str) or not raw_data.strip():
            raise ProviderError("PowerBrain mengembalikan respons kosong.")

        return ProviderResponse(
            provider=self.provider_id,
            model=request.model,
            content=raw_data.strip(),
        )
