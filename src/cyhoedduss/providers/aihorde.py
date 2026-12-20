"""AI Horde provider using its OpenAI-compatible endpoint."""

import json
from collections.abc import Mapping
from typing import Any

import httpx

from ..errors import ProviderError
from ..models import ProviderRequest, ProviderResponse, TokenUsage
from .compatibility import ProviderCompatibility
from .compatible import CompatibleProviderAdapter
from .transport import (
    GroqHTTPTransport,
    create_secure_ssl_context,
)


AIHORDE_MODELS = (
    "koboldcpp/Inkling-2-Mini",
    "koboldcpp/debug-Vesper-26B-A4B-Nocturne.i1-Q4_K_M_hb16",
    "Qwen/Qwen3.8-Flash-Next",
    "koboldcpp/debug-gemma-4-E2B-Queen-it-qat-q4_0-unquantized.i1-Q4_K_M",
    "llamacpp/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive",
    "koboldcpp/Qwen3-14B",
    "koboldcpp/Gemma-4-E4B-it-Ultra-Uncensored-Heretic",
    "Qwen/Qwen3.8-27B",
    "koboldcpp/L3-8B-Stheno-v3.2-Q5_K_M",
    "koboldcpp/Pantheon-Proto-RP-1.8-30B-A3B",
    "koboldcpp/Qwen3.6-35B-A3B",
    "koboldcpp/G4-MeroMero-26B-A4B-it-uncensored-heretic",
    "koboldcpp/Llama-3.2-3B-Instruct",
)


class AIHordeHTTPTransport(GroqHTTPTransport):
    """Reuse hardened transport with AI Horde endpoints."""

    BASE_URL = "https://oai.aihorde.net/v1/chat/completions"
    MODELS_URL = "https://oai.aihorde.net/v1/models"

    async def list_models(self, credential):
        if (
            not isinstance(credential, str)
            or not credential
            or len(credential) > 4096
            or "\\r" in credential
            or "\\n" in credential
        ):
            raise ProviderError("AI Horde credentials are unavailable.")

        headers = {
            "Authorization": f"Bearer {credential}",
            "accept": "application/json",
        }

        try:
            async with httpx.AsyncClient(
                verify=create_secure_ssl_context(),
                transport=self._httpx_transport,
                timeout=self.timeout,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                async with client.stream(
                    "GET", self.MODELS_URL, headers=headers
                ) as response:
                    if not 200 <= response.status_code < 300:
                        raise ProviderError(
                            "AI Horde model catalog request failed."
                        )

                    chunks = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > self.max_response_bytes:
                            raise ProviderError(
                                "AI Horde model catalog exceeds the size limit."
                            )
                        chunks.append(chunk)

                    try:
                        decoded = json.loads(b"".join(chunks))
                    except (ValueError, UnicodeError):
                        raise ProviderError(
                            "AI Horde returned invalid model catalog JSON."
                        ) from None

                    if (
                        not isinstance(decoded, Mapping)
                        or not isinstance(decoded.get("data"), list)
                    ):
                        raise ProviderError(
                            "AI Horde returned an invalid model catalog."
                        )

                    return decoded["data"]

        except ProviderError:
            raise
        except Exception:
            raise ProviderError(
                "AI Horde model catalog transport failed."
            ) from None


    async def list_model_status(self):
        """Fetch live worker counts from the official AI Horde API."""
        headers = {"accept": "application/json"}

        try:
            async with httpx.AsyncClient(
                verify=create_secure_ssl_context(),
                transport=self._httpx_transport,
                timeout=self.timeout,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                async with client.stream(
                    "GET",
                    "https://aihorde.net/api/v2/status/models?type=text",
                    headers=headers,
                ) as response:
                    if not 200 <= response.status_code < 300:
                        raise ProviderError(
                            "AI Horde model status request failed."
                        )

                    chunks = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > self.max_response_bytes:
                            raise ProviderError(
                                "AI Horde model status exceeds the size limit."
                            )
                        chunks.append(chunk)

                    try:
                        decoded = json.loads(b"".join(chunks))
                    except (ValueError, UnicodeError):
                        raise ProviderError(
                            "AI Horde returned invalid model status JSON."
                        ) from None

                    if not isinstance(decoded, list):
                        raise ProviderError(
                            "AI Horde returned invalid model status."
                        )

                    return decoded

        except ProviderError:
            raise
        except Exception:
            raise ProviderError(
                "AI Horde model status transport failed."
            ) from None


class AIHordeCompatibility(ProviderCompatibility):
    def encode_request(
        self, request: ProviderRequest
    ) -> Mapping[str, Any]:
        messages = []

        if request.system_instruction:
            messages.append({
                "role": "system",
                "content": (
                    "[CYHOEDDUSS SYSTEM INSTRUCTION]\\n"
                    + request.system_instruction
                ),
            })

        if request.persona_instruction:
            messages.append({
                "role": "system",
                "content": (
                    "[CYHOEDDUSS PERSONA INSTRUCTION]\\n"
                    + request.persona_instruction
                ),
            })

        messages.append({
            "role": "user",
            "content": request.message,
        })

        return {
            "model": request.model,
            "messages": messages,
            "max_tokens": 2048,
        }

    def decode_response(
        self,
        payload: Mapping[str, Any],
        request: ProviderRequest,
    ) -> ProviderResponse:
        if not isinstance(payload, Mapping):
            raise ProviderError("Invalid AI Horde response.")

        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ProviderError("AI Horde returned no response choice.")

        choice = choices[0]
        if not isinstance(choice, Mapping):
            raise ProviderError("Invalid AI Horde response choice.")

        message = choice.get("message")
        if not isinstance(message, Mapping):
            raise ProviderError("Invalid AI Horde response message.")

        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ProviderError("AI Horde returned empty response text.")

        metadata = payload.get("usage")
        usage = None

        if isinstance(metadata, Mapping):
            values = {}
            for key in (
                "prompt_tokens",
                "completion_tokens",
                "total_tokens",
            ):
                value = metadata.get(key)
                values[key] = (
                    value
                    if isinstance(value, int)
                    and not isinstance(value, bool)
                    and value >= 0
                    else None
                )

            if any(value is not None for value in values.values()):
                usage = TokenUsage(**values)

        request_id = payload.get("id")
        if not isinstance(request_id, str):
            request_id = None

        return ProviderResponse(
            provider="aihorde",
            model=request.model,
            content=content,
            request_id=request_id,
            usage=usage,
        )


class AIHordeProviderAdapter(CompatibleProviderAdapter):
    ANONYMOUS_KEY = "0000000000"

    def __init__(
        self,
        *,
        timeout: float = 120,
        max_response_bytes: int = 1_000_000,
        httpx_transport=None,
        auth_mode: str = "anonymous",
    ):
        if auth_mode not in ("anonymous", "api_key"):
            raise ValueError("Unsupported AI Horde authentication mode.")

        super().__init__("aihorde", AIHordeCompatibility())

        self.transport = AIHordeHTTPTransport(
            timeout=timeout,
            max_response_bytes=max_response_bytes,
            httpx_transport=httpx_transport,
        )

        self.auth_mode = auth_mode

    @property
    def requires_credentials(self):
        return self.auth_mode == "api_key"

    async def list_models(self, credential=None):
        if self.auth_mode == "api_key":
            if not isinstance(credential, str) or not credential:
                raise ProviderError(
                    "AI Horde API key is unavailable from Vault."
                )
            selected_credential = credential
        else:
            selected_credential = self.ANONYMOUS_KEY

        return await self.transport.list_models(selected_credential)

    async def _send_payload(self, payload):
        return await self.transport.create_chat_completion(
            payload, self.ANONYMOUS_KEY
        )

    async def _send_authenticated_payload(self, payload, credential):
        return await self.transport.create_chat_completion(
            payload, credential
        )

    async def _stream_payload(self, payload, emit):
        return await self.transport.stream_chat_completion(
            payload, self.ANONYMOUS_KEY, emit
        )

    async def _stream_authenticated_payload(
        self, payload, credential, emit
    ):
        return await self.transport.stream_chat_completion(
            payload, credential, emit
        )
