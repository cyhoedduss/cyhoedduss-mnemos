"""Z.ai Chat Completions provider integration."""

import json
from collections.abc import Mapping
from typing import Any

from ..errors import ProviderError
from ..models import ProviderRequest, ProviderResponse, TokenUsage
from .compatibility import ProviderCompatibility, decode_openai_tool_calls, detect_reasoning_effort, encode_openai_tools
from .compatible import CompatibleProviderAdapter
from .transport import ZaiHTTPTransport


def _decode_token_usage(payload: Mapping[str, Any]) -> TokenUsage | None:
    """Decode OpenAI-compatible token usage without trusting malformed values."""
    metadata = payload.get("usage")
    if not isinstance(metadata, Mapping):
        return None

    details = metadata.get("completion_tokens_details")
    reasoning = (
        details.get("reasoning_tokens")
        if isinstance(details, Mapping)
        else None
    )

    raw_values = {
        "prompt_tokens": metadata.get("prompt_tokens"),
        "completion_tokens": metadata.get("completion_tokens"),
        "total_tokens": metadata.get("total_tokens"),
        "thoughts_tokens": reasoning,
    }

    values = {
        name: value
        if isinstance(value, int)
        and not isinstance(value, bool)
        and value >= 0
        else None
        for name, value in raw_values.items()
    }

    if not any(value is not None for value in values.values()):
        return None

    return TokenUsage(**values)


class ZaiCompatibility(ProviderCompatibility):
    """Translate CYHOEDDUSS contexts into Z.ai chat messages."""

    def encode_request(
        self,
        request: ProviderRequest,
    ) -> Mapping[str, Any]:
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
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": messages,
            "max_tokens": 4096,
            "thinking": {"type": "enabled" if effort in ("medium", "high") else "disabled"},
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
            raise ProviderError("Invalid Z.ai response payload.")

        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ProviderError("Z.ai returned no response choice.")

        choice = choices[0]
        if not isinstance(choice, Mapping):
            raise ProviderError("Z.ai returned an invalid response choice.")

        message = choice.get("message")
        if not isinstance(message, Mapping):
            raise ProviderError("Z.ai returned an invalid message.")

        tool_calls = decode_openai_tool_calls(message)
        raw_content = message.get("content")
        if raw_content is None:
            content = ""
        elif isinstance(raw_content, str):
            content = raw_content
        else:
            raise ProviderError("Z.ai returned empty or invalid text.")
        if not content.strip() and not tool_calls:
            raise ProviderError("Z.ai returned empty or invalid text.")

        request_id = payload.get("id")
        if request_id is not None and not isinstance(request_id, str):
            request_id = None

        usage = _decode_token_usage(payload)

        return ProviderResponse(
            provider="zai",
            model=request.model,
            content=content,
            request_id=request_id,
            usage=usage,
            tool_calls=tool_calls,
        )


class ZaiProviderAdapter(CompatibleProviderAdapter):
    """Authenticated Z.ai adapter using Authorization: Bearer."""

    requires_credentials = True

    def __init__(
        self,
        *,
        timeout: float = 120,
        max_response_bytes: int = ZaiHTTPTransport.MAX_RESPONSE_BYTES,
        httpx_transport=None,
    ):
        super().__init__("zai", ZaiCompatibility())
        self.transport = ZaiHTTPTransport(
            timeout=timeout,
            max_response_bytes=max_response_bytes,
            httpx_transport=httpx_transport,
        )

    async def _send_payload(
        self,
        payload: dict[str, Any],
    ) -> Mapping[str, Any]:
        raise ProviderError("Z.ai requires authenticated requests.")

    async def _send_authenticated_payload(
        self,
        payload: dict[str, Any],
        credential: str,
    ) -> Mapping[str, Any]:
        return await self.transport.create_chat_completion(
            payload,
            credential,
        )

    async def _stream_authenticated_payload(
        self,
        payload: dict[str, Any],
        credential: str,
        emit,
    ) -> Mapping[str, Any]:
        return await self.transport.stream_chat_completion(
            payload,
            credential,
            emit,
        )
