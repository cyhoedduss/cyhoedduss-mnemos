from .transport import _finalize_sse_tool_calls, _merge_sse_tool_calls
"""Secure Cloudflare Workers AI Chat Completions transport."""

import json
import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

import httpx

from ..errors import ProviderError, ProviderHTTPError
from .transport import _extract_rate_limit_wait, _iter_sse_data, create_secure_ssl_context


CLOUDFLARE_MODELS = (
    "@cf/zai-org/glm-4.7-flash",
    "@cf/google/gemma-4-26b-a4b-it",
)


class CloudflareHTTPTransport:
    """Verified HTTPS transport for Cloudflare Workers AI."""

    BASE_URL = (
        "https://api.cloudflare.com/client/v4/accounts/"
        "{account_id}/ai/v1/chat/completions"
    )
    MAX_RESPONSE_BYTES = 1_000_000

    def __init__(
        self,
        *,
        timeout=90,
        max_response_bytes=MAX_RESPONSE_BYTES,
        httpx_transport=None,
    ):
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not 1 <= timeout <= 180
        ):
            raise ProviderError("Invalid provider timeout.")

        if (
            isinstance(max_response_bytes, bool)
            or not isinstance(max_response_bytes, int)
            or not 1 <= max_response_bytes <= 10_000_000
        ):
            raise ProviderError("Invalid provider response limit.")

        if httpx_transport is not None and not isinstance(
            httpx_transport, httpx.AsyncBaseTransport
        ):
            raise ProviderError("Invalid HTTP transport.")

        self.timeout = float(timeout)
        self.max_response_bytes = max_response_bytes
        self._httpx_transport = httpx_transport

    @staticmethod
    def _validate_credentials(credentials):
        if not isinstance(credentials, Mapping):
            raise ProviderError("Cloudflare credentials are unavailable.")

        if set(credentials.keys()) != {"account_id", "api_token"}:
            raise ProviderError("Invalid Cloudflare credentials.")

        account_id = credentials.get("account_id")
        api_token = credentials.get("api_token")

        if (
            not isinstance(account_id, str)
            or not re.fullmatch(r"[A-Fa-f0-9]{32}", account_id)
        ):
            raise ProviderError("Invalid Cloudflare Account ID.")

        if (
            not isinstance(api_token, str)
            or not api_token.strip()
            or len(api_token) > 8192
            or any(char in api_token for char in ("\r", "\n", "\x00"))
        ):
            raise ProviderError("Cloudflare credentials are unavailable.")

        return account_id, api_token

    @staticmethod
    def _validate_payload(payload):
        if not isinstance(payload, Mapping):
            raise ProviderError("Invalid Cloudflare request payload.")

        model = payload.get("model")
        if not isinstance(model, str) or not re.fullmatch(
            r"@(?:cf|hf)/[A-Za-z0-9][\w.-]*/[A-Za-z0-9][\w.-]*", model
        ):
            raise ProviderError("Unsupported Cloudflare model.")

        messages = payload.get("messages")
        if not isinstance(messages, list) or not messages:
            raise ProviderError("Invalid Cloudflare messages.")

        for message in messages:
            if not isinstance(message, Mapping):
                raise ProviderError("Invalid Cloudflare message.")
            if message.get("role") not in ("system", "user", "assistant"):
                raise ProviderError("Invalid Cloudflare message role.")
            if not isinstance(message.get("content"), str):
                raise ProviderError("Invalid Cloudflare message content.")

        return model

    def _url(self, account_id):
        return self.BASE_URL.format(account_id=quote(account_id, safe=""))

    @staticmethod
    def _headers(api_token, *, streaming=False):
        return {
            "Authorization": f"Bearer {api_token}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream" if streaming else "application/json",
        }

    async def create_chat_completion(self, payload, credentials):
        """Send a bounded non-streaming chat completion request."""
        self._validate_payload(payload)
        account_id, api_token = self._validate_credentials(credentials)

        try:
            async with httpx.AsyncClient(
                verify=create_secure_ssl_context(),
                transport=self._httpx_transport,
                timeout=self.timeout,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                async with client.stream(
                    "POST",
                    self._url(account_id),
                    headers=self._headers(api_token),
                    json=dict(payload),
                ) as response:
                    if not 200 <= response.status_code < 300:
                        raise ProviderHTTPError(
                            "Cloudflare returned an unsuccessful HTTP status.",
                            response.status_code,
                            retry_after=_extract_rate_limit_wait(response.headers),
                        )

                    chunks = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > self.max_response_bytes:
                            raise ProviderError(
                                "Cloudflare response exceeds the size limit."
                            )
                        chunks.append(chunk)

                    try:
                        decoded = json.loads(b"".join(chunks))
                    except (ValueError, UnicodeError):
                        raise ProviderError(
                            "Cloudflare returned invalid JSON."
                        ) from None

                    if not isinstance(decoded, Mapping):
                        raise ProviderError(
                            "Cloudflare returned an invalid response."
                        )
                    return decoded

        except ProviderError:
            raise
        except httpx.TransportError as exc:
            raise ProviderError(
                f"Cloudflare network error ({type(exc).__name__}): unavailable, timeout."
            ) from None
        except Exception as exc:
            raise ProviderError(
                f"Cloudflare transport request failed ({type(exc).__name__})."
            ) from None

    async def stream_chat_completion(
        self, payload, credentials, on_chunk
    ):
        """Stream SSE deltas and return a normalized chat completion."""
        self._validate_payload(payload)
        account_id, api_token = self._validate_credentials(credentials)

        if not callable(on_chunk):
            raise ProviderError("Invalid Cloudflare streaming callback.")

        request_payload = dict(payload)
        request_payload["stream"] = True

        text_parts = []
        tool_calls_acc: dict[int, dict[str, Any]] = {}
        request_id = None
        usage = None
        received_done = False

        try:
            async with httpx.AsyncClient(
                verify=create_secure_ssl_context(),
                transport=self._httpx_transport,
                timeout=self.timeout,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                async with client.stream(
                    "POST",
                    self._url(account_id),
                    headers=self._headers(api_token, streaming=True),
                    json=request_payload,
                ) as response:
                    if not 200 <= response.status_code < 300:
                        raise ProviderHTTPError(
                            "Cloudflare returned an unsuccessful HTTP status.",
                            response.status_code,
                            retry_after=_extract_rate_limit_wait(response.headers),
                        )

                    async for data in _iter_sse_data(
                        response, self.max_response_bytes, "Cloudflare"
                    ):
                        if data == "[DONE]":
                            received_done = True
                            break

                        try:
                            event = json.loads(data)
                        except (ValueError, UnicodeError):
                            raise ProviderError(
                                "Cloudflare returned invalid stream JSON."
                            ) from None

                        if not isinstance(event, Mapping):
                            raise ProviderError(
                                "Cloudflare returned an invalid stream event."
                            )

                        if event.get("error") is not None:
                            raise ProviderError(
                                "Cloudflare returned a streaming error."
                            )

                        event_id = event.get("id")
                        if isinstance(event_id, str):
                            request_id = event_id

                        event_usage = event.get("usage")
                        if isinstance(event_usage, Mapping):
                            usage = event_usage

                        choices = event.get("choices", [])
                        if not isinstance(choices, list):
                            raise ProviderError(
                                "Cloudflare returned invalid stream choices."
                            )

                        for choice in choices:
                            if not isinstance(choice, Mapping):
                                raise ProviderError(
                                    "Cloudflare returned an invalid stream choice."
                                )

                            delta = choice.get("delta", {})
                            if not isinstance(delta, Mapping):
                                raise ProviderError(
                                    "Cloudflare returned invalid stream delta."
                                )

                            if delta.get("tool_calls") is not None:
                                _merge_sse_tool_calls(tool_calls_acc, delta.get("tool_calls"))

                            content = delta.get("content")
                            if content is None:
                                continue
                            if not isinstance(content, str):
                                raise ProviderError(
                                    "Cloudflare returned invalid stream text."
                                )

                            if content:
                                text_parts.append(content)
                                on_chunk(content)

            answer = "".join(text_parts)
            tool_calls = _finalize_sse_tool_calls(tool_calls_acc)
            if not received_done or (not answer.strip() and not tool_calls):
                raise ProviderError(
                    "Cloudflare returned an incomplete or empty stream."
                )

            message_out: dict[str, Any] = {"role": "assistant", "content": answer}
            if tool_calls:
                message_out["tool_calls"] = tool_calls
            result = {
                "id": request_id,
                "choices": [
                    {"message": message_out}
                ],
            }
            if usage is not None:
                result["usage"] = usage
            return result

        except ProviderError:
            raise
        except httpx.TransportError as exc:
            raise ProviderError(
                f"Cloudflare network error ({type(exc).__name__}): unavailable, timeout."
            ) from None
        except Exception as exc:
            raise ProviderError(
                f"Cloudflare transport request failed ({type(exc).__name__})."
            ) from None
