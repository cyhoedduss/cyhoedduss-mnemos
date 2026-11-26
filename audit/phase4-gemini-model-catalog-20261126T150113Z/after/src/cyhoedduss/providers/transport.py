"""Secure TLS and bounded HTTPS transport for provider integrations."""

import json
import re
import ssl
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

import httpx

from ..errors import ProviderError


def create_secure_ssl_context() -> ssl.SSLContext:
    """Create a verified client TLS context with no insecure fallback."""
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
        return context
    except ProviderError:
        raise
    except Exception:
        raise ProviderError("Secure TLS context initialization failed.") from None


class GeminiHTTPTransport:
    """Gemini REST transport with verified TLS and bounded responses."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models/"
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
                        raise ProviderError(
                            "Gemini returned an unsuccessful HTTP status."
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


    async def list_models(
        self,
        credential: str,
    ) -> Mapping[str, Any]:
        """List Gemini models using the same verified, bounded transport."""
        if (
            not isinstance(credential, str)
            or not credential
            or len(credential) > 4096
            or "\\r" in credential
            or "\\n" in credential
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

    async def create_chat_completion(
        self,
        payload: Mapping[str, Any],
        credential: str,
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
                        raise ProviderError(
                            "Groq returned an unsuccessful HTTP status."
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
        except Exception:
            raise ProviderError("Groq transport request failed.") from None


class OpenRouterHTTPTransport:
    """Verified HTTPS transport with mandatory privacy routing policy."""

    BASE_URL = "https://openrouter.ai/api/v1/chat/completions"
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
                r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}",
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
                        raise ProviderError(
                            "OpenRouter returned an unsuccessful HTTP status."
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
