"""Google Gemini native generateContent provider integration."""

import contextvars
import json
from collections.abc import Mapping
from typing import Any

from ..errors import ProviderError
from ..models import NativeToolCall, ProviderRequest, ProviderResponse, TokenUsage
from .compatibility import ProviderCompatibility
from .compatible import CompatibleProviderAdapter
from .transport import GeminiHTTPTransport


_ACTIVE_MODEL = contextvars.ContextVar("cyhoedduss_gemini_model", default=None)


class GeminiCompatibility(ProviderCompatibility):
    """Translate CYHOEDDUSS context fields into Gemini's native payload."""

    def encode_request(
        self,
        request: ProviderRequest,
    ) -> Mapping[str, Any]:
        system_parts = []

        if request.system_instruction:
            system_parts.append({
                "text": "[CYHOEDDUSS SYSTEM INSTRUCTION]\n"
                + request.system_instruction
            })

        if request.persona_instruction:
            system_parts.append({
                "text": "[CYHOEDDUSS PERSONA INSTRUCTION]\n"
                + request.persona_instruction
            })

        payload = {}

        if system_parts:
            payload["systemInstruction"] = {"parts": system_parts}

        contents = []

        user_parts = [{"text": request.message}]
        for mime_type, b64_data in (request.images or ()):
            if mime_type and b64_data:
                user_parts.append({
                    "inline_data": {
                        "mime_type": str(mime_type),
                        "data": str(b64_data),
                    }
                })
        contents.append({
            "role": "user",
            "parts": user_parts,
        })

        for turn in request.tool_history or ():
            if not isinstance(turn, Mapping):
                continue
            model_parts = []
            for call in turn.get("calls") or ():
                if not isinstance(call, Mapping):
                    continue
                c_name = str(call.get("name", "")).strip()
                if not c_name:
                    continue
                c_args = call.get("arguments")
                fc: dict[str, Any] = {
                    "name": c_name,
                    "args": dict(c_args) if isinstance(c_args, Mapping) else {},
                }
                c_id = call.get("call_id")
                if isinstance(c_id, str) and c_id.strip():
                    fc["id"] = c_id.strip()
                part: dict[str, Any] = {"functionCall": fc}
                c_sig = call.get("thought_signature")
                if isinstance(c_sig, str) and c_sig:
                    part["thoughtSignature"] = c_sig
                model_parts.append(part)

            response_parts = []
            for res in turn.get("results") or ():
                if not isinstance(res, Mapping):
                    continue
                r_name = str(res.get("name", "")).strip()
                if not r_name:
                    continue
                fr: dict[str, Any] = {
                    "name": r_name,
                    "response": {"output": res.get("output", "")},
                }
                r_id = res.get("call_id")
                if isinstance(r_id, str) and r_id.strip():
                    fr["id"] = r_id.strip()
                response_parts.append({"functionResponse": fr})

            if model_parts and response_parts:
                contents.append({"role": "model", "parts": model_parts})
                contents.append({"role": "user", "parts": response_parts})

        payload["contents"] = contents
        if request.tools:
            decls = []
            for item in request.tools:
                if not isinstance(item, Mapping):
                    continue
                t_name = str(item.get("name", "")).strip()
                if not t_name:
                    continue
                params = item.get("parameters")
                if not isinstance(params, Mapping) or not params:
                    params = {"type": "object", "properties": {}}
                decls.append({
                    "name": t_name,
                    "description": str(item.get("description", "")).strip(),
                    "parameters": dict(params),
                })
            if decls:
                payload["tools"] = [{"functionDeclarations": decls}]
        elif request.web_search:
            payload["tools"] = [{"googleSearch": {}}]
        return payload

    def decode_response(
        self,
        payload: Mapping[str, Any],
        request: ProviderRequest,
    ) -> ProviderResponse:
        if not isinstance(payload, Mapping):
            raise ProviderError("Invalid Gemini response payload.")

        candidates = payload.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise ProviderError("Gemini returned no response candidate.")

        candidate = candidates[0]
        if not isinstance(candidate, Mapping):
            raise ProviderError("Gemini returned an invalid candidate.")

        content = candidate.get("content")
        if not isinstance(content, Mapping):
            raise ProviderError("Gemini returned an invalid content block.")

        parts = content.get("parts")
        if not isinstance(parts, list):
            raise ProviderError("Gemini returned invalid response parts.")

        text_parts = []
        tool_calls = []

        for part in parts:
            if not isinstance(part, Mapping):
                raise ProviderError("Gemini returned an invalid response part.")

            fc = part.get("functionCall")
            if isinstance(fc, Mapping):
                fc_name = fc.get("name")
                if isinstance(fc_name, str) and fc_name.strip():
                    fc_args = fc.get("args")
                    fc_id = fc.get("id")
                    thought_sig = part.get("thoughtSignature")
                    tool_calls.append(
                        NativeToolCall(
                            name=fc_name.strip(),
                            arguments=dict(fc_args) if isinstance(fc_args, Mapping) else {},
                            call_id=fc_id.strip() if isinstance(fc_id, str) and fc_id.strip() else "",
                            thought_signature=(
                                thought_sig if isinstance(thought_sig, str) and thought_sig else None
                            ),
                        )
                    )
                    continue

            if part.get("thought") is True:
                continue

            value = part.get("text")
            if value is not None:
                if not isinstance(value, str):
                    raise ProviderError("Gemini returned invalid text content.")
                text_parts.append(value)

        answer = "".join(text_parts)

        if not answer.strip() and not tool_calls:
            finish_reason = candidate.get("finishReason")
            if isinstance(finish_reason, str) and finish_reason and finish_reason != "STOP":
                raise ProviderError(
                    f"Gemini returned an empty text response ({finish_reason})."
                )
            raise ProviderError("Gemini returned an empty text response.")

        request_id = payload.get("responseId")
        if request_id is not None and not isinstance(request_id, str):
            request_id = None

        usage = None
        metadata = payload.get("usageMetadata")
        if isinstance(metadata, Mapping):
            fields = {
                "prompt_tokens": "promptTokenCount",
                "completion_tokens": "candidatesTokenCount",
                "total_tokens": "totalTokenCount",
                "thoughts_tokens": "thoughtsTokenCount",
            }
            values = {}
            for target, source in fields.items():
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

        sources = ()
        if request.web_search:
            from urllib.parse import urlsplit

            grounding = candidate.get('groundingMetadata')
            chunks = (
                grounding.get('groundingChunks', [])
                if isinstance(grounding, Mapping) else []
            )
            collected = []
            seen_urls = set()
            if isinstance(chunks, list):
                for chunk in chunks:
                    if not isinstance(chunk, Mapping):
                        continue
                    web = chunk.get('web')
                    if not isinstance(web, Mapping):
                        continue
                    uri = web.get('uri')
                    title = web.get('title')
                    if not isinstance(uri, str) or len(uri) > 2048:
                        continue
                    try:
                        parsed = urlsplit(uri)
                        valid = (
                            parsed.scheme in ('http', 'https')
                            and bool(parsed.hostname)
                            and parsed.username is None
                            and parsed.password is None
                            and not any(ch.isspace() for ch in uri)
                        )
                    except ValueError:
                        valid = False
                    if not valid or uri in seen_urls:
                        continue
                    if not isinstance(title, str) or not title.strip():
                        title = parsed.hostname
                    collected.append((title.strip()[:160], uri))
                    seen_urls.add(uri)
                    if len(collected) >= 8:
                        break
            sources = tuple(collected)

        return ProviderResponse(
            provider="gemini",
            model=request.model,
            content=answer,
            request_id=request_id,
            usage=usage,
            sources=sources,
            tool_calls=tuple(tool_calls),
        )


class GeminiProviderAdapter(CompatibleProviderAdapter):
    """Authenticated Gemini adapter using x-goog-api-key."""

    requires_credentials = True

    def __init__(
        self,
        *,
        timeout: float = 90,
        max_response_bytes: int = GeminiHTTPTransport.MAX_RESPONSE_BYTES,
        httpx_transport=None,
    ):
        super().__init__("gemini", GeminiCompatibility())
        self.transport = GeminiHTTPTransport(
            timeout=timeout,
            max_response_bytes=max_response_bytes,
            httpx_transport=httpx_transport,
        )

    async def send_authenticated(
        self,
        request: ProviderRequest,
        credential: str,
    ) -> ProviderResponse:
        token = _ACTIVE_MODEL.set(
            request.model if isinstance(request, ProviderRequest) else None
        )
        try:
            return await super().send_authenticated(request, credential)
        finally:
            _ACTIVE_MODEL.reset(token)

    async def probe_authenticated(
        self,
        request: ProviderRequest,
        credential: str,
    ) -> ProviderResponse:
        """Probe Gemini chat while preserving native transport errors."""
        if not isinstance(request, ProviderRequest):
            raise ProviderError("Invalid provider request.")
        request.validate()

        if not isinstance(credential, str) or not credential:
            raise ProviderError("Gemini credentials are unavailable.")

        token = _ACTIVE_MODEL.set(request.model)
        try:
            translated = self.compatibility.encode_request(request)
            if not isinstance(translated, Mapping):
                raise ProviderError("Invalid translated request.")

            payload = dict(translated)
            payload["generationConfig"] = {"maxOutputTokens": 64}

            raw = await self._send_authenticated_payload(
                payload, credential
            )
            if not isinstance(raw, Mapping):
                raise ProviderError("Invalid Gemini response payload.")

            response = self.compatibility.decode_response(raw, request)
            if not isinstance(response, ProviderResponse):
                raise ProviderError("Invalid Gemini normalized response.")

            if response.provider.strip().lower() != "gemini":
                raise ProviderError("Gemini provider identity mismatch.")

            if response.model != request.model:
                raise ProviderError("Gemini model identity mismatch.")

            return response
        finally:
            _ACTIVE_MODEL.reset(token)

    async def stream_authenticated(
        self,
        request: ProviderRequest,
        credential: str,
        on_chunk,
    ) -> ProviderResponse:
        token = _ACTIVE_MODEL.set(
            request.model if isinstance(request, ProviderRequest) else None
        )
        try:
            return await super().stream_authenticated(
                request, credential, on_chunk
            )
        finally:
            _ACTIVE_MODEL.reset(token)

    async def list_models_authenticated(
        self,
        credential: str,
    ) -> Mapping[str, Any]:
        """Retrieve the account-visible Gemini model catalogue."""
        if not isinstance(credential, str) or not credential:
            raise ProviderError("Gemini credentials are unavailable.")
        return await self.transport.list_models(credential)

    async def _send_payload(
        self,
        payload: dict[str, Any],
    ) -> Mapping[str, Any]:
        raise ProviderError("Gemini requires authenticated requests.")

    async def _stream_authenticated_payload(
        self,
        payload: dict[str, Any],
        credential: str,
        emit,
    ) -> Mapping[str, Any]:
        model = _ACTIVE_MODEL.get()
        if not isinstance(model, str):
            raise ProviderError("Gemini model context is unavailable.")

        return await self.transport.stream_generate_content(
            model,
            payload,
            credential,
            emit,
        )

    async def _send_authenticated_payload(
        self,
        payload: dict[str, Any],
        credential: str,
    ) -> Mapping[str, Any]:
        model = _ACTIVE_MODEL.get()
        if not isinstance(model, str):
            raise ProviderError("Gemini model context is unavailable.")

        return await self.transport.generate_content(
            model,
            payload,
            credential,
        )
