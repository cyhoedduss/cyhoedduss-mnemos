from dataclasses import replace
from collections.abc import Mapping

from . import error_log
from .errors import (
    ProviderError,
    ProviderHTTPError,
    ValidationError,
)
from .models import ProviderRequest, ProviderResponse, TokenUsage
from .persona.manager import PersonaManager
from .providers.permissions import ProviderPermissionManager
from .providers.registry import ProviderRegistry
from .providers.router import ProviderRouter


class CoreEngine:
    """Central coordinator for CYHOEDDUSS."""

    def __init__(
        self,
        persona_manager=None,
        provider_registry=None,
        provider_router=None,
        permission_manager=None,
        vault_session_manager=None,
    ):
        self.vault_session_manager = vault_session_manager
        self.persona_manager = persona_manager or PersonaManager()
        self.provider_registry = provider_registry or ProviderRegistry()
        self.permission_manager = (
            permission_manager or ProviderPermissionManager()
        )

        self.provider_router = provider_router or ProviderRouter(
            self.provider_registry
        )

        if self.provider_router.registry is not self.provider_registry:
            raise ValidationError(
                "Provider Router must use the Core Engine registry."
            )

    def register_provider(self, adapter) -> None:
        self.provider_registry.register(adapter)

    def unregister_provider(self, provider_id: str) -> None:
        self.provider_registry.unregister(provider_id)
        self.permission_manager.remove_provider(provider_id)

        if self.provider_router.default_provider == provider_id.strip().lower():
            self.provider_router.clear_default()

    def list_providers(self) -> list[str]:
        return list(self.provider_registry.list_all())

    def set_default_provider(self, provider_id: str) -> str:
        return self.provider_router.set_default(provider_id)

    def clear_default_provider(self) -> None:
        self.provider_router.clear_default()

    async def send_default(
        self,
        request: ProviderRequest,
    ) -> ProviderResponse:
        return await self.send(None, request)

    async def send(
        self,
        provider_id: str | None,
        request: ProviderRequest,
    ) -> ProviderResponse:
        return await self._send_logged(provider_id, request, None)

    async def send_stream(
        self,
        provider_id: str | None,
        request: ProviderRequest,
        on_chunk,
    ) -> ProviderResponse:
        if not callable(on_chunk):
            raise ValidationError("Invalid streaming callback.")
        return await self._send_logged(provider_id, request, on_chunk)

    async def _send_logged(self, provider_id, request, on_chunk):
        try:
            return await self._send(provider_id, request, on_chunk)
        except Exception as exc:
            model = getattr(request, "model", None)
            status = getattr(exc, "status_code", None)
            msg = f"{model}: {exc}"
            if isinstance(status, int) and not isinstance(status, bool) and f"HTTP {status}" not in msg:
                msg = f"{msg} [HTTP {status}]"
            error_log.capture_error(
                exc, f"provider.{provider_id or 'default'}", msg)
            raise

    async def _send(
        self,
        provider_id: str | None,
        request: ProviderRequest,
        on_chunk,
    ) -> ProviderResponse:
        if not isinstance(request, ProviderRequest):
            raise ValidationError("Invalid provider request.")

        request.validate()

        resolved_id, adapter = self.provider_router.resolve(provider_id)

        persona_instruction = None

        if not request.skip_persona and self.permission_manager.is_allowed(resolved_id, "persona"):
            getter = getattr(
                self.persona_manager,
                "instruction_for_active",
                None,
            )
            if callable(getter):
                persona_instruction = getter()
            else:
                # Kompatibilitas dengan PersonaManager pengganti di pengujian.
                active_persona = self.persona_manager.active()
                if active_persona:
                    persona_instruction = active_persona.to_instruction()

        memory_context = None
        if (
            resolved_id != "deepseek_web"
            and self.permission_manager.is_allowed(resolved_id, "memory")
        ):
            memory_context = request.memory_context

        system_instruction = request.system_instruction
        if memory_context:
            memory_header = "[CYHOEDDUSS SMART MEMORY CONTEXT]\n"
            available = (
                ProviderRequest.MAX_SYSTEM_INSTRUCTION_LENGTH
                - len(system_instruction or "")
                - len(memory_header)
                - 2
            )
            if available > 0:
                memory_block = memory_header + memory_context[:available]
                system_instruction = (
                    (system_instruction + "\n\n")
                    if system_instruction else ""
                ) + memory_block

        prepared_request = replace(
            request,
            system_instruction=system_instruction,
            persona_instruction=persona_instruction,
            memory_context=None,
        )

        try:
            requires_credentials = getattr(
                adapter, "requires_credentials", False
            )

            if not isinstance(requires_credentials, bool):
                raise ProviderError("Invalid provider authentication policy.")

            if requires_credentials:
                if self.vault_session_manager is None:
                    raise ProviderError("Provider credentials are unavailable.")

                credential_type = getattr(adapter, "credential_type", "string")

                if credential_type == "cloudflare":
                    getter = getattr(
                        self.vault_session_manager,
                        "get_cloudflare_credentials",
                        None,
                    )
                    if not callable(getter):
                        raise ProviderError(
                            "Cloudflare credentials are unavailable."
                        )

                    credential = getter()
                    if (
                        not isinstance(credential, Mapping)
                        or set(credential.keys()) != {"account_id", "api_token"}
                        or not isinstance(credential.get("account_id"), str)
                        or not isinstance(credential.get("api_token"), str)
                        or not credential.get("account_id")
                        or not credential.get("api_token")
                    ):
                        raise ProviderError(
                            "Cloudflare credentials are unavailable."
                        )
                elif credential_type == "deepseek_web":
                    getter = getattr(
                        self.vault_session_manager,
                        "get_deepseek_web_token",
                        None,
                    )
                    if not callable(getter):
                        raise ProviderError(
                            "DeepSeek Web credentials are unavailable."
                        )
                    credential = getter()
                    if not isinstance(credential, str) or not credential:
                        raise ProviderError(
                            "DeepSeek Web credentials are unavailable."
                        )
                elif credential_type == "string":
                    credential = self.vault_session_manager.get(resolved_id)
                    if not isinstance(credential, str) or not credential:
                        raise ProviderError(
                            "Provider credentials are unavailable."
                        )
                else:
                    raise ProviderError(
                        "Invalid provider credential type."
                    )

                if on_chunk is None:
                    response = await adapter.send_authenticated(
                        prepared_request, credential
                    )
                else:
                    response = await adapter.stream_authenticated(
                        prepared_request, credential, on_chunk
                    )
            else:
                if on_chunk is None:
                    response = await adapter.send(prepared_request)
                else:
                    response = await adapter.stream(
                        prepared_request, on_chunk
                    )

        except ProviderHTTPError as exc:
            if resolved_id == "gemini":
                raise
            if exc.status_code in (429, 502, 503, 504):
                raise ProviderHTTPError(
                    f"Request to provider '{resolved_id}' failed (HTTP {exc.status_code}).",
                    exc.status_code,
                    retry_after=getattr(exc, "retry_after", None),
                ) from None
            error_log.capture_error(
                exc, f"provider.{resolved_id}.http",
                f"{request.model}: HTTP {exc.status_code}")
            raise ProviderHTTPError(
                f"Request to provider '{resolved_id}' failed.",
                exc.status_code,
            ) from None
        except ProviderError as exc:
            detail = " ".join(str(exc).split())[:140]
            if detail and detail != f"Request to provider '{resolved_id}' failed.":
                raise ProviderError(
                    f"Request to provider '{resolved_id}' failed ({detail})"
                ) from None
            raise ProviderError(
                f"Request to provider '{resolved_id}' failed."
            ) from None
        except Exception:
            raise ProviderError(
                f"Request to provider '{resolved_id}' failed."
            ) from None

        if not isinstance(response, ProviderResponse):
            raise ProviderError("Provider returned an invalid response.")

        if (
            not isinstance(response.provider, str)
            or response.provider.strip().lower() != resolved_id
        ):
            raise ProviderError("Provider returned an invalid response identity.")

        if (
            not isinstance(response.model, str)
            or not response.model
            or len(response.model) > ProviderRequest.MAX_MODEL_LENGTH
            or response.model != request.model
        ):
            raise ProviderError("Provider returned an invalid response model.")

        has_tool_calls = bool(getattr(response, "tool_calls", ()))
        if (
            not isinstance(response.content, str)
            or (not has_tool_calls and not response.content.strip())
            or "\x00" in response.content
        ):
            raise ProviderError("Provider returned invalid response content.")

        try:
            response.content.encode("utf-8")
        except UnicodeEncodeError:
            raise ProviderError("Provider returned invalid response content.") from None

        if (
            response.request_id is not None
            and (
                not isinstance(response.request_id, str)
                or len(response.request_id) > 256
                or "\x00" in response.request_id
            )
        ):
            raise ProviderError("Provider returned invalid response metadata.")

        if (
            response.usage is not None
            and not isinstance(response.usage, TokenUsage)
        ):
            raise ProviderError("Provider returned invalid response metadata.")

        return response
