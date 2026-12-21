from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any

from ..models import ProviderRequest, ProviderResponse


class ProviderCompatibility(ABC):
    """Translate CYHOEDDUSS data into provider-specific formats."""

    @abstractmethod
    def encode_request(
        self,
        request: ProviderRequest,
    ) -> Mapping[str, Any]:
        """Convert an internal request into a provider payload."""
        raise NotImplementedError

    @abstractmethod
    def decode_response(
        self,
        payload: Mapping[str, Any],
        request: ProviderRequest,
    ) -> ProviderResponse:
        """Convert a provider response into the internal format."""
        raise NotImplementedError


import json as _json
from ..models import NativeToolCall


def encode_openai_tools(tools: tuple[Mapping[str, Any], ...]) -> list[dict[str, Any]]:
    encoded: list[dict[str, Any]] = []
    for item in tools:
        if not isinstance(item, Mapping):
            continue
        name = str(item.get("name", "")).strip()
        if not name:
            continue
        desc = str(item.get("description", "")).strip()
        params = item.get("parameters")
        if not isinstance(params, Mapping) or not params:
            params = {"type": "object", "properties": {}}
        encoded.append({
            "type": "function",
            "function": {
                "name": name,
                "description": desc,
                "parameters": dict(params),
            },
        })
    return encoded


def decode_openai_tool_calls(message: Mapping[str, Any]) -> tuple[NativeToolCall, ...]:
    raw_calls = message.get("tool_calls")
    if not isinstance(raw_calls, list) or not raw_calls:
        return ()
    parsed: list[NativeToolCall] = []
    for call in raw_calls:
        if not isinstance(call, Mapping):
            continue
        fn = call.get("function")
        if not isinstance(fn, Mapping):
            continue
        name = fn.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        raw_args = fn.get("arguments", {})
        args: dict[str, Any] = {}
        if isinstance(raw_args, Mapping):
            args = dict(raw_args)
        elif isinstance(raw_args, str) and raw_args.strip():
            try:
                loaded = _json.loads(raw_args)
                if isinstance(loaded, dict):
                    args = loaded
            except Exception:
                args = {}
        call_id = call.get("id")
        parsed.append(
            NativeToolCall(
                name=name.strip(),
                arguments=args,
                call_id=call_id if isinstance(call_id, str) else "",
            )
        )
    return tuple(parsed)


import re as _re

_HIGH_REASONING_RE = _re.compile(
    r"(?:analisis\s+mendalam|audit\s+lengkap|desain\s+sistem|arsitektur"
    r"|root\s*cause|buktikan|pembuktian|step[\s-]+by[\s-]+step|multi[\s-]+step)",
    _re.IGNORECASE,
)
_MEDIUM_REASONING_RE = _re.compile(
    r"(?:```|traceback|syntaxerror|typeerror|keyerror|valueerror|exception"
    r"|\bdebug(?:ging)?\b|\brefactor\b|\boptimasi\b|\bfix\s+bug\b"
    r"|\bbandingkan\b|\bimplementasi\b|\bbuat\s+skrip\b|\btulis\s+kode\b"
    r"|\bedit\s+file\b)",
    _re.IGNORECASE,
)
_LOW_REASONING_RE = _re.compile(
    r"(?:\bmengapa\b|\bkenapa\b|\bbagaimana\b|\bjelaskan\b|\bapa\s+beda\b)",
    _re.IGNORECASE,
)


def detect_reasoning_effort(request: ProviderRequest) -> str:
    """Classify request complexity locally into none | low | medium | high."""
    text = (request.message or "").strip()
    if len(text) >= 1200 or _HIGH_REASONING_RE.search(text):
        return "high"
    if _MEDIUM_REASONING_RE.search(text):
        return "medium"
    if len(text) >= 160 or _LOW_REASONING_RE.search(text):
        return "low"
    return "none"
