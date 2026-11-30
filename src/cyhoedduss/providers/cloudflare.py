"""Cloudflare Workers AI provider adapter."""

from collections.abc import Mapping
from typing import Any

from ..errors import ProviderError
from ..models import ProviderRequest, ProviderResponse, TokenUsage
from .base import ProviderAdapter
from .compatibility import ProviderCompatibility
from .cloudflare_transport import (
    CLOUDFLARE_MODELS,
    CloudflareHTTPTransport,
)


class CloudflareCompatibility(ProviderCompatibility):
    """Translate CYHOEDDUSS requests to OpenAI-compatible messages."""

    def encode_request(
        self, request: ProviderRequest
    ) -> Mapping[str, Any]:
        if not isinstance(request, ProviderRequest):
            raise ProviderError("Invalid provider request.")
        request.validate()

        messages = []

        if request.system_instruction:
            messages.append({
                "role": "system",
                "content": (
                    "[CYHOEDDUSS SYSTEM INSTRUCTION]\n"
                    + request.system_instruction
                ),
            })

        if request.persona_instruction:
            messages.append({
                "role": "system",
                "content": (
                    "[CYHOEDDUSS PERSONA INSTRUCTION]\n"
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
        }

    def decode_response(
        self,
        payload: Mapping[str, Any],
        request: ProviderRequest,
    ) -> ProviderResponse:
        if not isinstance(payload, Mapping):
            raise ProviderError("Invalid Cloudflare response payload.")

        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ProviderError("Cloudflare returned no response choice.")

        choice = choices[0]
        if not isinstance(choice, Mapping):
            raise ProviderError("Cloudflare returned an invalid response choice.")

        message = choice.get("message")
        if not isinstance(message, Mapping):
            raise ProviderError("Cloudflare returned an invalid response message.")

        answer = message.get("content")
        if not isinstance(answer, str) or not answer.strip():
            raise ProviderError("Cloudflare returned an empty text response.")

        request_id = payload.get("id")
        if not isinstance(request_id, str):
            request_id = None

        usage = None
        metadata = payload.get("usage")
        if isinstance(metadata, Mapping):
            values = {}
            for target, source in (
                ("prompt_tokens", "prompt_tokens"),
                ("completion_tokens", "completion_tokens"),
                ("total_tokens", "total_tokens"),
            ):
                value = metadata.get(source)
                values[target] = (
                    value
                    if isinstance(value, int)
                    and not isinstance(value, bool)
                    and value >= 0
                    else None
                )
            if any(value is not None for value in values.values()):
                usage = TokenUsage(**values)

        return ProviderResponse(
            provider="cloudflare",
            model=request.model,
            content=answer,
            request_id=request_id,
            usage=usage,
        )


class CloudflareProviderAdapter(ProviderAdapter):
    """Cloudflare adapter using structured Vault credentials."""

    provider_id = "cloudflare"
    requires_credentials = True
    credential_type = "cloudflare"

    def __init__(
        self,
        *,
        timeout=30,
        max_response_bytes=CloudflareHTTPTransport.MAX_RESPONSE_BYTES,
        httpx_transport=None,
    ):
        self.compatibility = CloudflareCompatibility()
        self.transport = CloudflareHTTPTransport(
            timeout=timeout,
            max_response_bytes=max_response_bytes,
            httpx_transport=httpx_transport,
        )

    async def send(self, request):
        raise ProviderError("Cloudflare requires authenticated requests.")

    async def stream(self, request, on_chunk):
        raise ProviderError("Cloudflare requires authenticated requests.")

    async def send_authenticated(self, request, credential):
        if not isinstance(request, ProviderRequest):
            raise ProviderError("Invalid provider request.")
        request.validate()

        translated = self.compatibility.encode_request(request)
        raw = await self.transport.create_chat_completion(
            translated, credential
        )
        return self.compatibility.decode_response(raw, request)

    async def stream_authenticated(self, request, credential, on_chunk):
        if not isinstance(request, ProviderRequest):
            raise ProviderError("Invalid provider request.")
        request.validate()

        translated = self.compatibility.encode_request(request)
        raw = await self.transport.stream_chat_completion(
            translated, credential, on_chunk
        )
        return self.compatibility.decode_response(raw, request)
