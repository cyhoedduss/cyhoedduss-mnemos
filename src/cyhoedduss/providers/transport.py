"""Secure TLS and bounded HTTPS transport for provider integrations."""

import json
import re
import ssl
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

import httpx

from ..errors import ProviderError, ProviderHTTPError


_ORIGINAL_SSL_DEFAULT_CONTEXT = ssl.create_default_context
_CACHED_SSL_CONTEXT: ssl.SSLContext | None = None


def create_secure_ssl_context() -> ssl.SSLContext:
    """Create a verified client TLS context with no insecure fallback."""
    global _CACHED_SSL_CONTEXT
    use_cache = ssl.create_default_context is _ORIGINAL_SSL_DEFAULT_CONTEXT
    if use_cache and _CACHED_SSL_CONTEXT is not None:
        return _CACHED_SSL_CONTEXT
    try:
        context = ssl.create_default_context(
            purpose=ssl.Purpose.SERVER_AUTH
        )
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.verify_mode = ssl.CERT_REQUIRED
        context.check_hostname = True

        if context.verify_mode != ssl.CERT_REQUIRED:
            raise ProviderError("TLS certificate verification is required.")
        if not context.check_hostname:
            raise ProviderError("TLS hostname verification is required.")
        if context.minimum_version < ssl.TLSVersion.TLSv1_2:
            raise ProviderError("TLS 1.2 or newer is required.")
        if use_cache:
            _CACHED_SSL_CONTEXT = context
        return context
    except ProviderError:
        raise
    except Exception:
        raise ProviderError("Secure TLS context initialization failed.") from None


async def _iter_sse_data(response, max_bytes: int, provider: str):
    """Yield Server-Sent Events data fields while enforcing a byte limit."""
    total = 0
    data_lines = []

    async for line in response.aiter_lines():
        total += len(line.encode("utf-8")) + 1
        if total > max_bytes:
            raise ProviderError(
                f"{provider} response exceeds the size limit."
            )
        line = line.rstrip("\r\n")

        if line == "":
            if data_lines:
                yield "\n".join(data_lines)
                data_lines.clear()
            continue

        if line.startswith(":"):
            continue

        field, separator, value = line.partition(":")
        if field == "data":
            if separator and value.startswith(" "):
                value = value[1:]
            data_lines.append(value)

    if data_lines:
        yield "\n".join(data_lines)


class GeminiHTTPTransport:
    """Gemini REST transport with verified TLS and bounded responses."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models/"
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

    async def generate_content(
        self,
        model: str,
        payload: Mapping[str, Any],
        credential: str,
    ) -> Mapping[str, Any]:
        if not isinstance(model, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", model
        ):
            raise ProviderError("Invalid Gemini model identifier.")

        if (
            not isinstance(credential, str)
            or not credential
            or len(credential) > 4096
            or "\r" in credential
            or "\n" in credential
        ):
            raise ProviderError("Gemini credentials are unavailable.")

        if not isinstance(payload, Mapping):
            raise ProviderError("Invalid Gemini request payload.")

        url = self.BASE_URL + quote(model, safe="") + ":generateContent"
        headers = {
            "x-goog-api-key": credential,
            "content-type": "application/json",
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
                    "POST", url, headers=headers, json=dict(payload)
                ) as response:
                    if not 200 <= response.status_code < 300:
                        diagnostic = ""
                        body_retry_delay = None
                        error_chunks = []
                        total = 0

                        try:
                            async for chunk in response.aiter_bytes():
                                remaining = 4096 - total
                                if remaining <= 0:
                                    break
                                part = chunk[:remaining]
                                error_chunks.append(part)
                                total += len(part)
                                if total >= 4096:
                                    break

                            decoded_error = json.loads(b"".join(error_chunks))
                            error_data = (
                                decoded_error.get("error")
                                if isinstance(decoded_error, Mapping)
                                else None
                            )
                            body_retry_delay = _parse_gemini_retry_delay(error_data)
                            provider_status = (
                                error_data.get("status")
                                if isinstance(error_data, Mapping)
                                else None
                            )
                            if (
                                isinstance(provider_status, str)
                                and re.fullmatch(
                                    r"[A-Z][A-Z0-9_]{0,63}",
                                    provider_status,
                                )
                            ):
                                diagnostic = f" ({provider_status})"
                        except Exception:
                            diagnostic = ""
                            body_retry_delay = None

                        hdr_retry_after = _parse_retry_after(response.headers)
                        raise ProviderHTTPError(
                            f"Gemini HTTP {response.status_code}{diagnostic}.",
                            response.status_code,
                            retry_after=(hdr_retry_after if hdr_retry_after is not None else body_retry_delay),
                        )

                    chunks = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > self.max_response_bytes:
                            raise ProviderError(
                                "Gemini response exceeds the size limit."
                            )
                        chunks.append(chunk)

                    try:
                        decoded = json.loads(b"".join(chunks))
                    except (ValueError, UnicodeError):
                        raise ProviderError(
                            "Gemini returned invalid JSON."
                        ) from None

                    if not isinstance(decoded, Mapping):
                        raise ProviderError(
                            "Gemini returned an invalid response."
                        )
                    return decoded
        except ProviderError:
            raise
        except Exception:
            raise ProviderError("Gemini transport request failed.") from None


    async def stream_generate_content(
        self,
        model: str,
        payload: Mapping[str, Any],
        credential: str,
        on_chunk,
    ) -> Mapping[str, Any]:
        """Stream Gemini SSE events and return the assembled response."""
        if not isinstance(model, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", model
        ):
            raise ProviderError("Invalid Gemini model identifier.")

        if (
            not isinstance(credential, str)
            or not credential
            or len(credential) > 4096
            or "\r" in credential
            or "\n" in credential
        ):
            raise ProviderError("Gemini credentials are unavailable.")

        if not isinstance(payload, Mapping) or not callable(on_chunk):
            raise ProviderError("Invalid Gemini streaming request.")

        url = self.BASE_URL + quote(model, safe="") + ":streamGenerateContent"
        headers = {
            "x-goog-api-key": credential,
            "content-type": "application/json",
            "accept": "text/event-stream",
        }
        text_parts = []
        response_id = None
        usage_metadata = {}
        grounding_metadata = None
        finish_reason = None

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
                    url,
                    params={"alt": "sse"},
                    headers=headers,
                    json=dict(payload),
                ) as response:
                    if not 200 <= response.status_code < 300:
                        diagnostic = ""
                        body_retry_delay = None
                        error_chunks = []
                        total = 0
                        try:
                            async for chunk in response.aiter_bytes():
                                remaining = 4096 - total
                                if remaining <= 0:
                                    break
                                part = chunk[:remaining]
                                error_chunks.append(part)
                                total += len(part)
                                if total >= 4096:
                                    break
                            decoded_error = json.loads(b"".join(error_chunks))
                            error_data = (
                                decoded_error.get("error")
                                if isinstance(decoded_error, Mapping)
                                else None
                            )
                            body_retry_delay = _parse_gemini_retry_delay(error_data)
                            provider_status = (
                                error_data.get("status")
                                if isinstance(error_data, Mapping)
                                else None
                            )
                            if (
                                isinstance(provider_status, str)
                                and re.fullmatch(
                                    r"[A-Z][A-Z0-9_]{0,63}",
                                    provider_status,
                                )
                            ):
                                diagnostic = f" ({provider_status})"
                        except Exception:
                            diagnostic = ""
                            body_retry_delay = None
                        hdr_retry_after = _parse_retry_after(response.headers)
                        raise ProviderHTTPError(
                            f"Gemini HTTP {response.status_code}{diagnostic}.",
                            response.status_code,
                            retry_after=(hdr_retry_after if hdr_retry_after is not None else body_retry_delay),
                        )

                    async for event_data in _iter_sse_data(
                        response, self.max_response_bytes, "Gemini"
                    ):
                        try:
                            event = json.loads(event_data)
                        except (ValueError, UnicodeError):
                            raise ProviderError(
                                "Gemini returned invalid streaming data."
                            ) from None

                        if not isinstance(event, Mapping):
                            raise ProviderError(
                                "Gemini returned an invalid streaming event."
                            )

                        if isinstance(event.get("error"), Mapping):
                            raise ProviderError(
                                "Gemini reported a streaming error."
                            )

                        event_id = event.get("responseId")
                        if isinstance(event_id, str):
                            response_id = event_id

                        metadata = event.get("usageMetadata")
                        if isinstance(metadata, Mapping):
                            usage_metadata = dict(metadata)

                        candidates = event.get("candidates", [])
                        if not isinstance(candidates, list):
                            raise ProviderError(
                                "Gemini returned invalid streaming candidates."
                            )

                        for candidate in candidates:
                            if not isinstance(candidate, Mapping):
                                raise ProviderError(
                                    "Gemini returned an invalid streaming candidate."
                                )
                            if "finishReason" in candidate:
                                candidate_finish = candidate.get("finishReason")
                                if not isinstance(candidate_finish, str) or not candidate_finish:
                                    raise ProviderError(
                                        "Gemini returned an invalid streaming finish reason."
                                    )
                                finish_reason = candidate_finish

                            gm = candidate.get("groundingMetadata")
                            if isinstance(gm, Mapping):
                                grounding_metadata = dict(gm)

                            content = candidate.get("content")
                            if content is None:
                                continue
                            if not isinstance(content, Mapping):
                                raise ProviderError(
                                    "Gemini returned invalid streaming content."
                                )
                            parts = content.get("parts", [])
                            if not isinstance(parts, list):
                                raise ProviderError(
                                    "Gemini returned invalid streaming parts."
                                )
                            for part in parts:
                                if not isinstance(part, Mapping):
                                    raise ProviderError(
                                        "Gemini returned an invalid streaming part."
                                    )
                                if part.get("thought") is True:
                                    continue
                                value = part.get("text")
                                if value is None:
                                    continue
                                if not isinstance(value, str):
                                    raise ProviderError(
                                        "Gemini returned invalid streaming text."
                                    )
                                if value:
                                    text_parts.append(value)
                                    on_chunk(value)

            answer = "".join(text_parts)
            if not answer.strip():
                raise ProviderError(
                    "Gemini returned an empty streaming response."
                )
            if finish_reason is None:
                raise ProviderError(
                    "Gemini stream ended before completion."
                )
            if finish_reason != "STOP":
                raise ProviderError(
                    "Gemini stream did not complete normally."
                )

            candidate_payload = {
                "content": {
                    "role": "model",
                    "parts": [{"text": answer}],
                }
            }
            if grounding_metadata is not None:
                candidate_payload["groundingMetadata"] = grounding_metadata
            return {
                "responseId": response_id,
                "candidates": [candidate_payload],
                "usageMetadata": usage_metadata,
            }
        except ProviderError:
            raise
        except Exception:
            raise ProviderError("Gemini streaming request failed.") from None

    async def list_models(
        self,
        credential: str,
    ) -> Mapping[str, Any]:
        """List Gemini models using the same verified, bounded transport."""
        if (
            not isinstance(credential, str)
            or not credential
            or len(credential) > 4096
            or "\r" in credential
            or "\n" in credential
        ):
            raise ProviderError("Gemini credentials are unavailable.")

        url = self.BASE_URL.rstrip("/")
        headers = {
            "x-goog-api-key": credential,
            "accept": "application/json",
        }
        models = []
        page_token = None

        try:
            async with httpx.AsyncClient(
                verify=create_secure_ssl_context(),
                transport=self._httpx_transport,
                timeout=self.timeout,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                for _ in range(10):
                    params = {"pageSize": 1000}
                    if page_token:
                        params["pageToken"] = page_token

                    async with client.stream(
                        "GET", url, headers=headers, params=params
                    ) as response:
                        if not 200 <= response.status_code < 300:
                            raise ProviderError(
                                "Gemini model catalogue request failed."
                            )

                        chunks = []
                        total = 0
                        async for chunk in response.aiter_bytes():
                            total += len(chunk)
                            if total > self.max_response_bytes:
                                raise ProviderError(
                                    "Gemini response exceeds the size limit."
                                )
                            chunks.append(chunk)

                    try:
                        decoded = json.loads(b"".join(chunks))
                    except (ValueError, UnicodeError):
                        raise ProviderError(
                            "Gemini returned invalid catalogue JSON."
                        ) from None

                    if not isinstance(decoded, Mapping):
                        raise ProviderError(
                            "Gemini returned an invalid model catalogue."
                        )

                    page_models = decoded.get("models", [])
                    if not isinstance(page_models, list):
                        raise ProviderError(
                            "Gemini returned an invalid model list."
                        )
                    models.extend(page_models)

                    page_token = decoded.get("nextPageToken")
                    if page_token is None:
                        return {"models": models}
                    if (
                        not isinstance(page_token, str)
                        or not page_token
                        or len(page_token) > 4096
                    ):
                        raise ProviderError(
                            "Gemini returned an invalid pagination token."
                        )

                if page_token:
                    raise ProviderError(
                        "Gemini model catalogue has too many pages."
                    )

            return {"models": models}
        except ProviderError:
            raise
        except Exception:
            raise ProviderError(
                "Gemini model catalogue request failed."
            ) from None


def _merge_sse_tool_calls(
    acc: dict[int, dict[str, Any]],
    raw_calls: Any,
) -> None:
    """Accumulate OpenAI-compatible streaming delta.tool_calls chunks by index."""
    if not isinstance(raw_calls, list):
        return
    for item in raw_calls:
        if not isinstance(item, Mapping):
            continue
        raw_idx = item.get("index", 0)
        idx = raw_idx if isinstance(raw_idx, int) and not isinstance(raw_idx, bool) and raw_idx >= 0 else 0
        slot = acc.setdefault(
            idx,
            {
                "id": "",
                "type": "function",
                "function": {"name": "", "arguments": ""},
            },
        )
        call_id = item.get("id")
        if isinstance(call_id, str) and call_id:
            slot["id"] = call_id
        call_type = item.get("type")
        if isinstance(call_type, str) and call_type:
            slot["type"] = call_type
        fn = item.get("function")
        if isinstance(fn, Mapping):
            fn_name = fn.get("name")
            if isinstance(fn_name, str) and fn_name:
                slot["function"]["name"] += fn_name
            fn_args = fn.get("arguments")
            if isinstance(fn_args, str):
                slot["function"]["arguments"] += fn_args


def _finalize_sse_tool_calls(acc: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        acc[idx]
        for idx in sorted(acc)
        if acc[idx]["function"]["name"].strip()
    ]



def _parse_gemini_retry_delay(error_data: Mapping[str, Any] | None) -> float | None:
    if not isinstance(error_data, Mapping):
        return None
    details = error_data.get("details")
    if not isinstance(details, list):
        return None
    for item in details:
        if not isinstance(item, Mapping):
            continue
        raw = item.get("retryDelay")
        if isinstance(raw, str):
            m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)s\s*", raw)
            if m:
                val = float(m.group(1))
                if 0 < val <= 86_400.0:
                    return val
        elif isinstance(raw, Mapping):
            secs = raw.get("seconds")
            nanos = raw.get("nanos", 0)
            if isinstance(secs, (int, float)) and not isinstance(secs, bool):
                val = float(secs) + (float(nanos) / 1e9 if isinstance(nanos, (int, float)) else 0.0)
                if 0 < val <= 86_400.0:
                    return val
    return None


def _parse_retry_after(headers: Mapping[str, Any] | None) -> float | None:
    """Parse HTTP Retry-After header (delta-seconds or HTTP-date) into seconds."""
    if not headers:
        return None
    raw = headers.get("retry-after")
    if raw is None and isinstance(headers, Mapping):
        for k, v in headers.items():
            if isinstance(k, str) and k.lower() == "retry-after":
                raw = v
                break
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        seconds = float(text)
    except ValueError:
        try:
            from datetime import datetime, timezone
            from email.utils import parsedate_to_datetime

            dt = parsedate_to_datetime(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            delta = (dt - datetime.now(timezone.utc)).total_seconds()
            return max(0.0, delta)
        except Exception:
            return None
    if seconds < 0 or seconds != seconds or seconds == float("inf"):
        return None
    return seconds


def _extract_rate_limit_wait(headers: Mapping[str, Any] | None) -> float | None:
    """Return Retry-After seconds, falling back to future X-RateLimit-Reset timestamp."""
    ra = _parse_retry_after(headers)
    if ra is not None:
        return ra
    if not headers:
        return None
    raw = headers.get("x-ratelimit-reset")
    if raw is None and isinstance(headers, Mapping):
        for k, v in headers.items():
            if isinstance(k, str) and k.lower() == "x-ratelimit-reset":
                raw = v
                break
    if raw is None:
        return None
    try:
        import time
        val = float(str(raw).strip())
        if val > 1_000_000_000_000:
            val /= 1000.0
        if val > 1_000_000_000:
            diff = val - time.time()
            if diff > 0:
                return min(diff, 86_400.0)
        elif 0 < val <= 86_400.0:
            return val
    except ValueError:
        return None
    return None

class GroqHTTPTransport:
    """Verified HTTPS transport for Groq Chat Completions."""

    BASE_URL = "https://api.groq.com/openai/v1/chat/completions"
    MAX_RESPONSE_BYTES = 1_000_000

    def __init__(
        self,
        *,
        timeout: float = 30,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
        httpx_transport: httpx.AsyncBaseTransport | None = None,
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

    async def stream_chat_completion(
        self,
        payload: Mapping[str, Any],
        credential: str,
        on_chunk,
    ) -> Mapping[str, Any]:
        """Stream Groq SSE deltas and return a normalized full response."""
        if not isinstance(payload, Mapping) or not callable(on_chunk):
            raise ProviderError("Invalid Groq streaming request.")

        model = payload.get("model")
        if (
            not isinstance(model, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}", model)
            or ".." in model
        ):
            raise ProviderError("Invalid Groq model identifier.")
        if (
            not isinstance(credential, str)
            or not credential
            or len(credential) > 4096
            or "\r" in credential
            or "\n" in credential
        ):
            raise ProviderError("Groq credentials are unavailable.")

        request_payload = dict(payload)
        request_payload["stream"] = True
        if not request_payload.get("tools"):
            request_payload["stream_options"] = {"include_usage": True}
        headers = {
            "Authorization": f"Bearer {credential}",
            "content-type": "application/json",
            "accept": "text/event-stream",
            "User-Agent": "CYHOEDDUSS-MNEMOS/2.4",
        }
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
                    "POST", self.BASE_URL, headers=headers, json=request_payload
                ) as response:
                    if not 200 <= response.status_code < 300:
                        raise ProviderHTTPError(
                            f"Groq returned HTTP {response.status_code}.",
                            response.status_code,
                            retry_after=_parse_retry_after(response.headers),
                        )
                    async for data in _iter_sse_data(
                        response, self.max_response_bytes, "Groq"
                    ):
                        if data == "[DONE]":
                            received_done = True
                            break
                        try:
                            event = json.loads(data)
                        except (ValueError, UnicodeError):
                            raise ProviderError("Groq returned invalid stream JSON.") from None
                        if not isinstance(event, Mapping):
                            raise ProviderError("Groq returned an invalid stream event.")
                        if event.get("error") is not None:
                            raise ProviderError("Groq returned a streaming error.")

                        event_id = event.get("id")
                        if isinstance(event_id, str):
                            request_id = event_id
                        event_usage = event.get("usage")
                        if isinstance(event_usage, Mapping):
                            usage = event_usage

                        choices = event.get("choices", [])
                        if not isinstance(choices, list):
                            raise ProviderError("Groq returned invalid stream choices.")
                        for choice in choices:
                            if not isinstance(choice, Mapping):
                                raise ProviderError("Groq returned an invalid stream choice.")
                            delta = choice.get("delta", {})
                            if not isinstance(delta, Mapping):
                                raise ProviderError("Groq returned invalid stream delta.")
                            if delta.get("tool_calls") is not None:
                                _merge_sse_tool_calls(tool_calls_acc, delta.get("tool_calls"))
                            content = delta.get("content")
                            if content is None:
                                continue
                            if not isinstance(content, str):
                                raise ProviderError("Groq returned invalid stream text.")
                            if content:
                                text_parts.append(content)
                                on_chunk(content)

            answer = "".join(text_parts)
            tool_calls = _finalize_sse_tool_calls(tool_calls_acc)
            if not received_done or (not answer.strip() and not tool_calls):
                raise ProviderError("Groq returned an incomplete or empty stream.")

            message_out: dict[str, Any] = {"role": "assistant", "content": answer}
            if tool_calls:
                message_out["tool_calls"] = tool_calls
            result = {
                "id": request_id,
                "choices": [{"message": message_out}],
            }
            if usage is not None:
                result["usage"] = usage
            return result
        except ProviderError:
            raise
        except Exception as exc:
            if isinstance(exc, httpx.TransportError):
                raise ProviderError(
                    f"Groq network error ({type(exc).__name__}): unavailable, timeout."
                ) from None
            raise ProviderError(
                f"Groq transport request failed ({type(exc).__name__})."
            ) from None

    async def create_chat_completion(
        self,
        payload: Mapping[str, Any],
        credential: str,
        *,
        _retrying_no_tool: bool = False,
    ) -> Mapping[str, Any]:
        if not isinstance(payload, Mapping):
            raise ProviderError("Invalid Groq request payload.")

        model = payload.get("model")
        if (
            not isinstance(model, str)
            or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}",
                model,
            )
            or ".." in model
        ):
            raise ProviderError("Invalid Groq model identifier.")

        if (
            not isinstance(credential, str)
            or not credential
            or len(credential) > 4096
            or "\r" in credential
            or "\n" in credential
        ):
            raise ProviderError("Groq credentials are unavailable.")

        headers = {
            "Authorization": f"Bearer {credential}",
            "content-type": "application/json",
            "accept": "application/json",
            "User-Agent": "CYHOEDDUSS-MNEMOS/2.4",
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
                    "POST",
                    self.BASE_URL,
                    headers=headers,
                    json=dict(payload),
                ) as response:
                    if not 200 <= response.status_code < 300:
                        err_detail = ""
                        try:
                            raw_err = await response.aread()
                            parsed_err = json.loads(raw_err[:2048].decode("utf-8", errors="ignore"))
                            if isinstance(parsed_err, Mapping):
                                eobj = parsed_err.get("error")
                                if isinstance(eobj, Mapping) and eobj.get("message"):
                                    err_detail = " ".join(str(eobj["message"]).split())[:300]
                        except Exception:
                            pass
                        msg = (
                            f"Groq returned HTTP {response.status_code}: {err_detail}"
                            if err_detail
                            else f"Groq returned HTTP {response.status_code}."
                        )
                        if (
                            not _retrying_no_tool
                            and response.status_code == 400
                            and "tool choice is none" in err_detail.lower()
                            and not payload.get("tools")
                        ):
                            retry_payload = dict(payload)
                            msgs = list(retry_payload.get("messages") or [])
                            msgs.append({
                                "role": "system",
                                "content": "IMPORTANT: No tools are available on this turn. Respond directly in plain text without calling any tool.",
                            })
                            retry_payload["messages"] = msgs
                            retry_payload["temperature"] = 0.2
                            return await self.create_chat_completion(
                                retry_payload,
                                credential,
                                _retrying_no_tool=True,
                            )
                        raise ProviderHTTPError(
                            msg,
                            response.status_code,
                            retry_after=_parse_retry_after(response.headers),
                        )

                    chunks = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > self.max_response_bytes:
                            raise ProviderError(
                                "Groq response exceeds the size limit."
                            )
                        chunks.append(chunk)

                    try:
                        decoded = json.loads(b"".join(chunks))
                    except (ValueError, UnicodeError):
                        raise ProviderError(
                            "Groq returned invalid JSON."
                        ) from None

                    if not isinstance(decoded, Mapping):
                        raise ProviderError(
                            "Groq returned an invalid response."
                        )
                    return decoded

        except ProviderError:
            raise
        except Exception as exc:
            if isinstance(exc, httpx.TransportError):
                raise ProviderError(
                    f"Groq network error ({type(exc).__name__}): unavailable, timeout."
                ) from None
            raise ProviderError(
                f"Groq transport request failed ({type(exc).__name__})."
            ) from None


class ZaiHTTPTransport:
    """Verified HTTPS transport for Z.ai Chat Completions."""

    BASE_URL = "https://api.z.ai/api/paas/v4/chat/completions"
    MAX_RESPONSE_BYTES = 1_000_000

    def __init__(
        self,
        *,
        timeout: float = 120,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
        httpx_transport: httpx.AsyncBaseTransport | None = None,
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

    async def stream_chat_completion(
        self,
        payload: Mapping[str, Any],
        credential: str,
        on_chunk,
    ) -> Mapping[str, Any]:
        """Stream Z.ai SSE deltas and return a normalized full response."""
        if not isinstance(payload, Mapping) or not callable(on_chunk):
            raise ProviderError("Invalid Z.ai streaming request.")

        model = payload.get("model")
        if (
            not isinstance(model, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}", model)
            or ".." in model
        ):
            raise ProviderError("Invalid Z.ai model identifier.")
        if (
            not isinstance(credential, str)
            or not credential
            or len(credential) > 4096
            or "\r" in credential
            or "\n" in credential
        ):
            raise ProviderError("Z.ai credentials are unavailable.")

        request_payload = dict(payload)
        request_payload["stream"] = True
        request_payload["stream_options"] = {"include_usage": True}
        headers = {
            "Authorization": f"Bearer {credential}",
            "content-type": "application/json",
            "accept": "text/event-stream",
        }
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
                    "POST", self.BASE_URL, headers=headers, json=request_payload
                ) as response:
                    if not 200 <= response.status_code < 300:
                        raise ProviderHTTPError(
                            f"Z.ai returned HTTP status {response.status_code}.",
                            response.status_code,
                            retry_after=_extract_rate_limit_wait(response.headers),
                        )
                    async for data in _iter_sse_data(
                        response, self.max_response_bytes, "Z.ai"
                    ):
                        if data == "[DONE]":
                            received_done = True
                            break
                        try:
                            event = json.loads(data)
                        except (ValueError, UnicodeError):
                            raise ProviderError("Z.ai returned invalid stream JSON.") from None
                        if not isinstance(event, Mapping):
                            raise ProviderError("Z.ai returned an invalid stream event.")
                        if event.get("error") is not None:
                            raise ProviderError("Z.ai returned a streaming error.")

                        event_id = event.get("id")
                        if isinstance(event_id, str):
                            request_id = event_id
                        event_usage = event.get("usage")
                        if isinstance(event_usage, Mapping):
                            usage = event_usage

                        choices = event.get("choices", [])
                        if not isinstance(choices, list):
                            raise ProviderError("Z.ai returned invalid stream choices.")
                        for choice in choices:
                            if not isinstance(choice, Mapping):
                                raise ProviderError("Z.ai returned an invalid stream choice.")
                            delta = choice.get("delta", {})
                            if not isinstance(delta, Mapping):
                                raise ProviderError("Z.ai returned invalid stream delta.")
                            fr = choice.get("finish_reason")
                            if fr in ("network_error", "sensitive", "model_context_window_exceeded"):
                                raise ProviderError(f"Z.ai stream terminated: {fr}.")
                            if delta.get("tool_calls") is not None:
                                _merge_sse_tool_calls(tool_calls_acc, delta.get("tool_calls"))
                            content = delta.get("content")
                            if content is None:
                                continue
                            if not isinstance(content, str):
                                raise ProviderError("Z.ai returned invalid stream text.")
                            if content:
                                text_parts.append(content)
                                on_chunk(content)

            answer = "".join(text_parts)
            tool_calls = _finalize_sse_tool_calls(tool_calls_acc)
            if not received_done or (not answer.strip() and not tool_calls):
                raise ProviderError("Z.ai returned an incomplete or empty stream.")

            message_out: dict[str, Any] = {"role": "assistant", "content": answer}
            if tool_calls:
                message_out["tool_calls"] = tool_calls
            result = {
                "id": request_id,
                "choices": [{"message": message_out}],
            }
            if usage is not None:
                result["usage"] = usage
            return result
        except ProviderError:
            raise
        except Exception:
            raise ProviderError("Z.ai transport request failed.") from None

    async def create_chat_completion(
        self,
        payload: Mapping[str, Any],
        credential: str,
        *,
        timeout: float | None = None,
    ) -> Mapping[str, Any]:
        if not isinstance(payload, Mapping):
            raise ProviderError("Invalid Z.ai request payload.")

        model = payload.get("model")
        if (
            not isinstance(model, str)
            or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}",
                model,
            )
            or ".." in model
        ):
            raise ProviderError("Invalid Z.ai model identifier.")

        if (
            not isinstance(credential, str)
            or not credential
            or len(credential) > 4096
            or "\r" in credential
            or "\n" in credential
        ):
            raise ProviderError("Z.ai credentials are unavailable.")

        headers = {
            "Authorization": f"Bearer {credential}",
            "content-type": "application/json",
            "accept": "application/json",
        }

        request_timeout = self.timeout if timeout is None else timeout
        if (
            isinstance(request_timeout, bool)
            or not isinstance(request_timeout, (int, float))
            or not 1 <= request_timeout <= 180
        ):
            raise ProviderError("Invalid provider timeout.")

        try:
            async with httpx.AsyncClient(
                verify=create_secure_ssl_context(),
                transport=self._httpx_transport,
                timeout=float(request_timeout),
                follow_redirects=False,
                trust_env=False,
            ) as client:
                async with client.stream(
                    "POST",
                    self.BASE_URL,
                    headers=headers,
                    json=dict(payload),
                ) as response:
                    if not 200 <= response.status_code < 300:
                        raise ProviderHTTPError(
                            "Z.ai returned an unsuccessful HTTP status.",
                            response.status_code,
                            retry_after=_extract_rate_limit_wait(response.headers),
                        )

                    chunks = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > self.max_response_bytes:
                            raise ProviderError(
                                "Z.ai response exceeds the size limit."
                            )
                        chunks.append(chunk)

                    try:
                        decoded = json.loads(b"".join(chunks))
                    except (ValueError, UnicodeError):
                        raise ProviderError(
                            "Z.ai returned invalid JSON."
                        ) from None

                    if not isinstance(decoded, Mapping):
                        raise ProviderError(
                            "Z.ai returned an invalid response."
                        )
                    return decoded

        except ProviderError:
            raise
        except Exception:
            raise ProviderError("Z.ai transport request failed.") from None


class OpenRouterHTTPTransport:
    """Verified HTTPS transport with mandatory privacy routing policy."""

    BASE_URL = "https://openrouter.ai/api/v1/chat/completions"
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

    async def create_chat_completion(
        self,
        payload: Mapping[str, Any],
        credential: str,
    ) -> Mapping[str, Any]:
        if not isinstance(payload, Mapping):
            raise ProviderError("Invalid OpenRouter request payload.")

        model = payload.get("model")
        if (
            not isinstance(model, str)
            or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9._/:-]{0,127}",
                model,
            )
            or ".." in model
        ):
            raise ProviderError("Invalid OpenRouter model identifier.")

        if (
            not isinstance(credential, str)
            or not credential
            or len(credential) > 4096
            or "\r" in credential
            or "\n" in credential
        ):
            raise ProviderError("OpenRouter credentials are unavailable.")

        # Privacy controls are enforced here, not accepted from caller input.
        request_payload = dict(payload)
        request_payload.pop("provider", None)
        if model == "openrouter/free" or model.endswith(":free"):
            request_payload["provider"] = {
                "data_collection": "allow",
            }
        else:
            request_payload["provider"] = {
                "data_collection": "deny",
                "zdr": True,
            }

        headers = {
            "Authorization": f"Bearer {credential}",
            "Content-Type": "application/json",
            "Accept": "application/json",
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
                    "POST",
                    self.BASE_URL,
                    headers=headers,
                    json=request_payload,
                ) as response:
                    if not 200 <= response.status_code < 300:
                        raise ProviderHTTPError(
                            "OpenRouter returned HTTP status "
                            f"{response.status_code}.",
                            response.status_code,
                            retry_after=_extract_rate_limit_wait(response.headers),
                        )

                    chunks = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > self.max_response_bytes:
                            raise ProviderError(
                                "OpenRouter response exceeds the size limit."
                            )
                        chunks.append(chunk)

                    try:
                        decoded = json.loads(b"".join(chunks))
                    except (ValueError, UnicodeError):
                        raise ProviderError(
                            "OpenRouter returned invalid JSON."
                        ) from None

                    if not isinstance(decoded, Mapping):
                        raise ProviderError(
                            "OpenRouter returned an invalid response."
                        )
                    return decoded

        except ProviderError:
            raise
        except Exception:
            raise ProviderError(
                "OpenRouter transport request failed."
            ) from None
