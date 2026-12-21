"""Cloudflare Workers AI provider adapter."""

from collections.abc import Mapping
from typing import Any

from ..errors import ProviderError
from ..models import ProviderRequest, ProviderResponse, TokenUsage
from .base import ProviderAdapter
from .compatibility import ProviderCompatibility, decode_openai_tool_calls, detect_reasoning_effort, encode_openai_tools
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

        if request.images:
            user_content: Any = [{"type": "text", "text": request.message}]
            for mime_type, b64_data in request.images:
                if mime_type and b64_data:
                    user_content.append({
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime_type};base64,{b64_data}"},
                    })
        else:
            user_content = request.message

        messages.append({
            "role": "user",
            "content": user_content,
        })

        effort = detect_reasoning_effort(request)
        cf_effort = "max" if effort == "high" else effort
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": messages,
            "max_completion_tokens": 2048,
            "reasoning_effort": cf_effort,
        }
        if request.tools:
            payload["tools"] = encode_openai_tools(request.tools)
            payload["tool_choice"] = "auto"
        return payload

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

        tool_calls = decode_openai_tool_calls(message)
        raw_content = message.get("content")
        if raw_content is None:
            answer = ""
        elif isinstance(raw_content, str):
            answer = raw_content
        else:
            raise ProviderError("Cloudflare returned an empty text response.")
        if not answer.strip() and not tool_calls:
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
            tool_calls=tool_calls,
        )


class CloudflareProviderAdapter(ProviderAdapter):
    """Cloudflare adapter using structured Vault credentials."""

    provider_id = "cloudflare"
    requires_credentials = True
    credential_type = "cloudflare"

    def __init__(
        self,
        *,
        timeout=90,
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
