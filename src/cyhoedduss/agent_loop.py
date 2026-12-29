"""Provider-agnostic multi-turn Agent Tool Loop for CYHOEDDUSS NEXUS."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
import contextvars
import inspect
import json
import re
from typing import Any, Awaitable, Callable

from . import error_log
from .errors import ValidationError
from .models import ProviderRequest, ProviderResponse


ToolHandler = Callable[[dict[str, Any]], Any | Awaitable[Any]]


from .permission_policy import OUTBOUND_TOOLS, outbound_reason

_WEB_TAINT: contextvars.ContextVar[bool] = contextvars.ContextVar("web_taint", default=False)
_TOOL_CALL_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any] = field(default_factory=dict)
    handler: ToolHandler | None = None
    requires_confirmation: bool = False

    def __post_init__(self):
        if not isinstance(self.name, str) or not re.fullmatch(
            r"[a-zA-Z_][a-zA-Z0-9_]{0,63}", self.name
        ):
            raise ValidationError("Invalid tool name.")
        if not isinstance(self.description, str) or not self.description.strip():
            raise ValidationError("Tool description cannot be empty.")
        if self.handler is not None and not callable(self.handler):
            raise ValidationError("Tool handler must be callable.")


class ToolRegistry:
    """Registry of safe, inspectable tools exposed to the Agent Tool Loop."""

    def __init__(self):
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if not isinstance(spec, ToolSpec):
            raise ValidationError("Invalid ToolSpec.")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def list_specs(self) -> tuple[ToolSpec, ...]:
        return tuple(self._tools.values())

    def to_tool_schemas(self) -> tuple[dict[str, Any], ...]:
        return tuple(
            {
                "name": spec.name,
                "description": spec.description,
                "parameters": dict(spec.parameters) if spec.parameters else {"type": "object", "properties": {}},
            }
            for spec in self._tools.values()
        )

    def format_prompt(self) -> str:
        if not self._tools:
            return ""
        lines = [
            "[CYHOEDDUSS AGENT TOOL LOOP]",
            "Anda dapat memanggil tool bila diperlukan untuk menjawab akurat.",
            "Jika ingin memanggil tool, balas HANYA dengan objek JSON berikut:",
            '{"tool_call": {"name": "NAMA_TOOL", "arguments": {}}}',
            "Jika sudah siap menjawab pengguna, balas langsung dengan teks biasa (tanpa JSON tool_call).",
            "Jika target tidak jelas dan tindakannya sulit dibatalkan, tanyakan dulu.",
            "Jangan menyatakan berhasil tanpa bukti dari hasil tool terbaru.",
            "",
            "Tool tersedia:",
        ]
        for spec in self._tools.values():
            params = json.dumps(spec.parameters, ensure_ascii=False)
            lines.append(f"- {spec.name}: {spec.description} | args={params}")
        return "\n".join(lines)


_CODE_FENCE_RE = re.compile(
    r"\x60\x60\x60(?:json)?\s*(\{.*?\})\s*\x60\x60\x60",
    re.DOTALL | re.IGNORECASE,
)


_XML_FUNC_RE = re.compile(
    r"<tool_call>\s*<function=([A-Za-z0-9_.-]+)>\s*(.*?)\s*</function>\s*</tool_call>",
    re.DOTALL | re.IGNORECASE,
)
_XML_PARAM_RE = re.compile(
    r"<parameter=([A-Za-z0-9_.-]+)>\s*(.*?)\s*</parameter>",
    re.DOTALL | re.IGNORECASE,
)
_XML_ARGKEY_CALL_RE = re.compile(
    r"<tool_call>\s*([A-Za-z0-9_.-]+)\s*(<arg_key>.*?)</tool_call>",
    re.DOTALL | re.IGNORECASE,
)
_XML_ARGKV_RE = re.compile(
    r"<arg_key>\s*(.*?)\s*</arg_key>\s*<arg_value>\s*(.*?)\s*</arg_value>",
    re.DOTALL | re.IGNORECASE,
)
_XML_JSON_CALL_RE = re.compile(
    r"<tool_call>\s*(\{.*?\})\s*</tool_call>",
    re.DOTALL | re.IGNORECASE,
)
_LEAK_TOOL_CALL_RE = re.compile(
    r"(?:^|\n)[ \t]*\[TOOL_CALL:[^\n]*\]\s*",
    re.IGNORECASE,
)
_LEAK_TOOL_RESULT_BLOCK_RE = re.compile(
    r"(?:^|\n)[ \t]*\[TOOL_RESULT\s+for\s+[^\]]+\]:?\s*(?:\[CYHOEDDUSS WEB SEARCH RESULTS\])?\s*",
    re.IGNORECASE,
)
_LEAK_XML_TOOL_RE = re.compile(
    r"<tool_call>.*?</tool_call>",
    re.DOTALL | re.IGNORECASE,
)


def _coerce_xml_arg(raw: str) -> Any:
    val = raw.strip()
    if val.lower() == "true":
        return True
    if val.lower() == "false":
        return False
    if val.lower() in ("null", "none"):
        return None
    if (val.startswith("{") and val.endswith("}")) or (val.startswith("[") and val.endswith("]")):
        try:
            return json.loads(val)
        except Exception:
            return val
    return val


def sanitize_tool_leak(text: str) -> str:
    """Strip echoed [TOOL_CALL:...], [TOOL_RESULT...], or dangling <tool_call> tags."""
    if not isinstance(text, str) or not text:
        return text
    if (
        "[TOOL_CALL:" not in text
        and "[TOOL_RESULT" not in text
        and "<tool_call>" not in text.lower()
    ):
        return text
    cleaned = _LEAK_XML_TOOL_RE.sub("", text)
    cleaned = _LEAK_TOOL_CALL_RE.sub("\n", cleaned)
    cleaned = _LEAK_TOOL_RESULT_BLOCK_RE.sub("\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned


def _repair_tool_call_json(raw: str) -> dict[str, Any] | None:
    """Best-effort repair for truncated/misbracketed JSON tool_call emitted by small/free models."""
    s = raw.strip()
    if not s.startswith("{") or "tool_call" not in s:
        return None
    normalized_chars: list[str] = []
    in_str = False
    esc = False
    for ch in s:
        if in_str:
            if esc:
                normalized_chars.append(ch)
                esc = False
            elif ch == "\\":
                normalized_chars.append(ch)
                esc = True
            elif ch == '"':
                normalized_chars.append(ch)
                in_str = False
            elif ch == "\n":
                normalized_chars.append("\\n")
            elif ch == "\r":
                continue
            else:
                normalized_chars.append(ch)
        else:
            if ch == '"':
                in_str = True
            normalized_chars.append(ch)
    s = "".join(normalized_chars)

    attempts = [s]
    if s.endswith(("]", ")")):
        attempts.append(s[:-1] + "}")
        attempts.append(s[:-1] + "}}")
    for base in list(attempts):
        open_b = base.count("{")
        close_b = base.count("}")
        if open_b > close_b and (open_b - close_b) <= 3:
            attempts.append(base + "}" * (open_b - close_b))

    for cand in attempts:
        try:
            data = json.loads(cand)
        except Exception:
            continue
        if isinstance(data, dict) and isinstance(data.get("tool_call"), dict):
            return data
    return None


def parse_tool_call(text: str) -> tuple[str, dict[str, Any]] | None:
    """Extract a structured tool_call from model output, or return None."""
    if not isinstance(text, str) or "tool_call" not in text:
        return None

    def _try_parse_call(raw: str) -> tuple[str, dict[str, Any]] | None:
        try:
            data = json.loads(raw)
        except Exception:
            return None
        if not isinstance(data, dict):
            return None
        call = data.get("tool_call")
        if not isinstance(call, dict):
            return None
        name = call.get("name")
        arguments = call.get("arguments", {})
        if isinstance(name, str) and name.strip() and isinstance(arguments, dict):
            return name.strip(), arguments
        return None

    stripped = text.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        parsed = _try_parse_call(stripped)
        if parsed is not None:
            return parsed

    for match in _CODE_FENCE_RE.finditer(text):
        parsed = _try_parse_call(match.group(1).strip())
        if parsed is not None:
            return parsed

    start = text.find("{")
    while start != -1:
        depth = 0
        in_string = False
        escape = False
        next_pos = start + 1
        for idx in range(start, len(text)):
            ch = text[idx]
            if in_string:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_string = False
            else:
                if ch == '"':
                    in_string = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        snippet = text[start:idx + 1]
                        if "tool_call" in snippet:
                            parsed = _try_parse_call(snippet)
                            if parsed is not None:
                                return parsed
                        else:
                            next_pos = idx + 1
                        break
        start = text.find("{", next_pos)

    # Fallback A: <tool_call>{"name": ..., "arguments": {...}}</tool_call>
    for match in _XML_JSON_CALL_RE.finditer(text):
        try:
            data = json.loads(match.group(1))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        inner = data.get("tool_call") if isinstance(data.get("tool_call"), dict) else data
        name = inner.get("name")
        arguments = inner.get("arguments", inner.get("parameters", {}))
        if isinstance(name, str) and name.strip() and isinstance(arguments, dict):
            return name.strip(), arguments

    # Fallback B: <tool_call><function=NAME><parameter=KEY>VAL</parameter></function></tool_call>
    func_match = _XML_FUNC_RE.search(text)
    if func_match:
        name = func_match.group(1).strip()
        body = func_match.group(2)
        arguments: dict[str, Any] = {}
        for pm in _XML_PARAM_RE.finditer(body):
            arguments[pm.group(1).strip()] = _coerce_xml_arg(pm.group(2))
        if name:
            return name, arguments

    # Fallback C: <tool_call>NAME<arg_key>KEY</arg_key><arg_value>VAL</arg_value></tool_call>
    ak_match = _XML_ARGKEY_CALL_RE.search(text)
    if ak_match:
        name = ak_match.group(1).strip()
        body = ak_match.group(2)
        arguments = {}
        for kv in _XML_ARGKV_RE.finditer(body):
            arguments[kv.group(1).strip()] = _coerce_xml_arg(kv.group(2))
        if name:
            return name, arguments

    # Fallback D: repair malformed JSON tool_call (missing closing '}' / trailing ']' / raw newline)
    idx_tc = text.find('{"tool_call"')
    if idx_tc == -1:
        idx_tc = text.find('{ "tool_call"')
    if idx_tc != -1:
        repaired = _repair_tool_call_json(text[idx_tc:])
        if repaired is not None:
            call = repaired.get("tool_call")
            if isinstance(call, dict):
                name = call.get("name")
                arguments = call.get("arguments", {})
                if isinstance(name, str) and name.strip() and isinstance(arguments, dict):
                    return name.strip(), arguments

    return None


def parse_tool_calls(text: str, max_calls: int = 8) -> list[tuple[str, dict[str, Any]]]:
    """Extract one or more text-fallback tool calls (<tool_call> or JSON) in order."""
    if not isinstance(text, str) or not text.strip():
        return []
    results = []
    xml_blocks = list(re.finditer(r"<tool_call>\s*(.*?)\s*</tool_call>", text, re.S | re.I))
    if xml_blocks:
        for m in xml_blocks:
            parsed = parse_tool_call(m.group(0))
            if parsed is not None:
                results.append(parsed)
                if len(results) >= max_calls:
                    break
        if results:
            return results
    decoder = json.JSONDecoder()
    pos, n = 0, len(text)
    while pos < n and len(results) < max_calls:
        idx = text.find("{", pos)
        if idx == -1:
            break
        try: obj, end_idx = decoder.raw_decode(text, idx)
        except ValueError:
            pos = idx + 1
            continue
        if isinstance(obj, dict) and isinstance(obj.get("tool_call"), dict):
            tc = obj["tool_call"]
            name, args = tc.get("name"), tc.get("arguments", {})
            if isinstance(name, str) and name.strip() and isinstance(args, dict):
                results.append((name.strip(), args))
                pos = end_idx
                continue
        pos = idx + 1
    if results:
        return results
    single = parse_tool_call(text)
    return [single] if single is not None else []


class AgentLoopRunner:
    """Executes multi-turn tool calling on top of a single-turn send_fn."""

    MAX_TOOL_OUTPUT_CHARS = 6_000
    DEFAULT_WEB_READ_TOOLS = frozenset({"web_search", "read_url", "delegate_task", "delegate_tasks"})
    DEFAULT_PRIVATE_DATA_TAINT_TOOLS = frozenset({
        "memory_search",
        "history_search",
        "read_storage_file",
        "search_storage",
        "list_storage_files",
        "read_workspace_file",
    })
    DEFAULT_CACHEABLE_TOOLS = frozenset({"web_search", "read_url", "memory_search", "history_search", "list_storage_files", "read_storage_file", "search_storage"})
    DEFAULT_FILE_CACHE_TOOLS = frozenset({"list_storage_files", "read_storage_file", "search_storage"})
    DEFAULT_MUTATING_TOOLS = frozenset({
        "write_storage_file",
        "edit_storage_file",
        "move_storage_file",
        "copy_storage_file",
        "trash_storage_file",
        "create_storage_dir",
        "run_storage_python",
    })

    def __init__(
        self,
        send_fn: Callable[[ProviderRequest], Awaitable[ProviderResponse]],
        registry: ToolRegistry,
        *,
        max_steps: int = 4,
        confirm_fn: Callable[[ToolSpec, dict[str, Any]], bool] | None = None,
        on_tool_call: Callable[[str, dict[str, Any]], None] | None = None,
        taint_state: Any | None = None,
        supports_native_tools: bool = False,
        max_tool_output_chars: int = MAX_TOOL_OUTPUT_CHARS,
        max_working_chars: int = 24_000,
        tool_output_limits: dict[str, int] | None = None,
        max_calls_per_step: int = 8,
        history_compact_threshold: int = 20_000,
        history_compact_item_chars: int = 1_200,
        preflight_token_limit: int | None = None,
        mutating_tools: set[str] | frozenset[str] | tuple[str, ...] | None = None,
        stream_final_fn: Callable[[ProviderRequest], Awaitable[ProviderResponse]] | None = None,
        todo_status_fn: Callable[[], str] | None = None,
        task_token_budget: int | None = None,
        tool_cache: dict[str, str] | None = None,
    ):
        if not callable(send_fn):
            raise ValidationError("send_fn must be callable.")
        if isinstance(max_steps, bool) or not isinstance(max_steps, int) or not 1 <= max_steps <= 20:
            raise ValidationError("max_steps must be between 1 and 20.")
        self.send_fn = send_fn
        self.initial_tainted = False
        self.used_web = False
        self.registry = registry
        self.max_steps = max_steps
        self.confirm_fn = confirm_fn
        self.on_tool_call = on_tool_call
        self.taint_state = taint_state
        self.supports_native_tools = bool(supports_native_tools)
        self.max_tool_output_chars = int(max_tool_output_chars) if max_tool_output_chars > 0 else self.MAX_TOOL_OUTPUT_CHARS
        self.max_working_chars = int(max_working_chars) if max_working_chars > 0 else 24_000
        self.tool_output_limits = dict(tool_output_limits or {})
        self.max_calls_per_step = int(max_calls_per_step) if max_calls_per_step > 0 else 8
        self.history_compact_threshold = (
            int(history_compact_threshold) if history_compact_threshold > 0 else 20_000
        )
        self.history_compact_item_chars = (
            int(history_compact_item_chars) if history_compact_item_chars > 0 else 1_200
        )
        self.preflight_token_limit = (
            int(preflight_token_limit)
            if preflight_token_limit is not None and int(preflight_token_limit) > 0
            else None
        )
        self.mutating_tools = (
            frozenset(mutating_tools)
            if mutating_tools is not None
            else self.DEFAULT_MUTATING_TOOLS
        )
        self.stream_final_fn = stream_final_fn
        self.todo_status_fn = todo_status_fn
        self.task_token_budget = int(task_token_budget) if task_token_budget is not None and int(task_token_budget) > 0 else None
        self.tool_cache: dict[str, str] | None = tool_cache
        self._last_cumulative_tokens = 0
        self._budget_baseline_tokens = 0

    def apply_provider_profile(self, provider_id: str | None, model: str | None = None) -> None:
        from .providers.profiles import get_provider_profile
        prof = get_provider_profile(provider_id, model)
        self.max_tool_output_chars = prof.max_tool_output_chars
        self.max_working_chars = prof.max_working_chars
        self.tool_output_limits = dict(prof.tool_output_limits or {})
        self.max_calls_per_step = prof.max_calls_per_step
        self.history_compact_threshold = prof.history_compact_threshold
        self.history_compact_item_chars = prof.history_compact_item_chars
        self.preflight_token_limit = prof.preflight_token_limit
        self.task_token_budget = prof.task_token_budget
        self._budget_baseline_tokens = self._last_cumulative_tokens

    @classmethod
    def compact_request_for_profile(
        cls,
        request: ProviderRequest,
        provider_id: str | None,
        model: str | None = None,
    ) -> ProviderRequest:
        from .providers.profiles import get_provider_profile

        prof = get_provider_profile(provider_id, model)
        limit = prof.preflight_token_limit
        if limit is None or limit <= 0:
            return request
        sys_txt = request.system_instruction or ""
        schemas = request.tools or ()
        if request.tool_history:
            hist = list(request.tool_history)
            if cls._estimate_request_tokens(request.message, sys_txt, schemas, hist) > limit:
                hist = cls._compact_structured_history(hist, threshold=1, item_chars=250)
                while (
                    len(hist) > 1
                    and cls._estimate_request_tokens(request.message, sys_txt, schemas, hist) > limit
                ):
                    hist.pop(0)
                return replace(request, tool_history=tuple(hist))
            return request
        if cls._estimate_request_tokens(request.message, sys_txt, schemas, ()) > limit:
            overhead = cls._estimate_request_tokens("", sys_txt, schemas, ())
            budget = max(
                1_000,
                min(prof.max_working_chars, int(max(300, limit - overhead) * 3.2)),
            )
            if len(request.message) > budget:
                # Pertahankan awal (permintaan asli) dan ekor (hasil terbaru).
                marker = "\n...[dipadatkan]...\n"
                head = budget // 3
                tail = budget - head - len(marker)
                text = request.message
                return replace(request, message=text[:head] + marker + text[-tail:])
        return request

    @staticmethod
    def _estimate_request_tokens(
        message: str,
        system_instruction: str,
        tool_schemas: tuple[dict[str, Any], ...],
        tool_history: tuple[dict[str, Any], ...] | list[dict[str, Any]],
    ) -> int:
        chars = len(message or "") + len(system_instruction or "")
        if tool_schemas:
            chars += len(json.dumps(tool_schemas, ensure_ascii=False))
        if tool_history:
            for turn in tool_history:
                for res in turn.get("results", ()):
                    chars += len(str(res.get("output", "")))
        return chars // 4

    @staticmethod
    def _normalize_call_signature(tool_name: str, arguments: dict[str, Any]) -> tuple[str, str]:
        normalized: dict[str, Any] = {}
        for k, v in (arguments or {}).items():
            if isinstance(v, str) and k == "query":
                normalized[k] = " ".join(v.strip().lower().split())
            elif isinstance(v, str) and k in {"url", "text"}:
                normalized[k] = " ".join(v.strip().split())
            else:
                normalized[k] = v
        return (tool_name, json.dumps(normalized, sort_keys=True, ensure_ascii=False))

    @staticmethod
    def _compact_structured_history(
        history: list[dict[str, Any]],
        *,
        threshold: int,
        item_chars: int,
    ) -> list[dict[str, Any]]:
        if len(history) <= 1 or threshold <= 0 or item_chars <= 0:
            return history
        total_chars = sum(
            len(str(res.get("output", "")))
            for turn in history
            for res in turn.get("results", ())
        )
        if total_chars <= threshold:
            return history
        compacted: list[dict[str, Any]] = []
        last_idx = len(history) - 1
        for idx, turn in enumerate(history):
            if idx == last_idx:
                compacted.append(turn)
                continue
            new_results = []
            for res in turn.get("results", ()):
                out = str(res.get("output", ""))
                if len(out) > item_chars:
                    trimmed = out[:item_chars].rstrip() + "\n...[diringkas]"
                    new_results.append({**res, "output": trimmed})
                else:
                    new_results.append(res)
            compacted.append({
                "calls": turn.get("calls", ()),
                "results": tuple(new_results),
            })
        return compacted

    async def _execute_tool(self, name: str, arguments: dict[str, Any], *, force_confirm: bool = False, confirm_reason: str = "") -> str:
        spec = self.registry.get(name)
        if spec is None:
            return f"[TOOL_ERROR] Tool '{name}' tidak ditemukan."
        if spec.requires_confirmation or force_confirm:
            if self.confirm_fn is None:
                answer = False
            else:
                try:
                    answer = self.confirm_fn(
                        spec,
                        arguments,
                        force_confirm=force_confirm,
                        confirm_reason=confirm_reason,
                    )
                except TypeError:
                    answer = self.confirm_fn(spec, arguments)
            if not answer:
                if self.confirm_fn is not None and answer is None:
                    return (
                        f"[TOOL_DENIED] Konfirmasi tool '{name}' kedaluwarsa tanpa jawaban; "
                        "aksi tidak dijalankan. Ini bukan kesalahan teknis."
                    )
                reason = f" ({confirm_reason})" if confirm_reason else ""
                return f"[TOOL_DENIED] Pengguna menolak eksekusi tool '{name}'{reason}. Ini bukan kesalahan teknis."
        if spec.handler is None:
            return f"[TOOL_ERROR] Tool '{name}' tidak memiliki handler."
        call_args = arguments
        if name == "read_url" and isinstance(arguments, dict):
            eff_limit = self.tool_output_limits.get(name, self.max_tool_output_chars)
            call_args = {**arguments, "_output_limit": eff_limit}
        try:
            result = spec.handler(call_args)
            if inspect.isawaitable(result):
                result = await result
            if isinstance(result, (dict, list)):
                rendered = json.dumps(result, ensure_ascii=False, indent=2)
            else:
                rendered = str(result)
        except Exception as exc:
            error_log.capture_error(exc, f"tool.{name}")
            return f"[TOOL_ERROR] Gagal menjalankan '{name}': {exc}"

        limit = self.tool_output_limits.get(name, self.max_tool_output_chars)
        if len(rendered) > limit:
            rendered = rendered[:limit] + "\n...[terpotong]"
        return rendered

    @staticmethod
    def _append_system(base: str | None, extra: str) -> str:
        if not extra:
            return base or ""
        if not base:
            return extra[:ProviderRequest.MAX_SYSTEM_INSTRUCTION_LENGTH]
        available = ProviderRequest.MAX_SYSTEM_INSTRUCTION_LENGTH - len(base) - 2
        if available <= 0:
            return base
        return f"{base}\n\n{extra[:available]}"

    async def run(self, request: ProviderRequest) -> ProviderResponse:
        token = _WEB_TAINT.set(self.initial_tainted or _WEB_TAINT.get())
        try:
            return await self._run_loop(request)
        finally:
            _WEB_TAINT.reset(token)

    async def _run_loop(self, request: ProviderRequest) -> ProviderResponse:
        tool_prompt = self.registry.format_prompt()
        if not tool_prompt:
            return await self.send_fn(request)

        from .context_compression import compact_tool_working_message

        tool_schemas = self.registry.to_tool_schemas()
        use_native_tools = bool(tool_schemas) and self.supports_native_tools
        tool_steps = []
        structured_tool_history: list[dict[str, Any]] = []
        replay_thought_signatures = False
        working_message = request.message
        last_call_sig = None
        repeat_count = 0
        seen_calls: dict[str, int] = {}
        storage_search_count = 0
        web_tainted = _WEB_TAINT.get() or bool(getattr(self.taint_state, "web_tainted", False))
        private_tainted = bool(getattr(self.taint_state, "private_data_tainted", False))
        cumulative_tokens = 0
        native_hint = (
            "[CYHOEDDUSS AGENT]\n"
            "Gunakan tool yang tersedia melalui function calling bila diperlukan untuk menjawab akurat. "
            "Untuk informasi dinamis/terkini (cuaca, berita, harga, jadwal, hari ini atau beberapa hari ke depan), "
            "prioritaskan web_search atau read_url lebih dulu sebelum mengandalkan file lama di storage. "
            "Setelah menulis atau mengedit skrip .py, periksa syntax_error bila ada (langsung perbaiki dulu dengan edit_storage_file); "
            "jika sudah valid dan perlu diuji, ajukan run_storage_python lalu perbaiki bila muncul error runtime. "
            "Jika tool yang dibutuhkan belum ada di daftar deklarasi dan 'muat_tool' tersedia, panggil muat_tool lalu langsung gunakan tool yang baru dimuat pada langkah berikutnya. "
            "Jangan menulis JSON tool_call, tag <tool_call>, atau menyalin blok [TOOL_CALL: ...] / [TOOL_RESULT ...] secara manual sebagai teks."
        )
        system_native = self._append_system(request.system_instruction, native_hint)
        system_fallback = self._append_system(request.system_instruction, tool_prompt)
        malformed_tool_retry_used = False
        newly_loaded_tools: list[str] = []

        for _step in range(self.max_steps):
            if _step > 0:
                tool_schemas = self.registry.to_tool_schemas()
                _tp_now = self.registry.format_prompt()
                if _tp_now:
                    system_fallback = self._append_system(request.system_instruction, _tp_now)
            step_msg = working_message
            if len(step_msg) > ProviderRequest.MAX_MESSAGE_LENGTH:
                step_msg = step_msg[-ProviderRequest.MAX_MESSAGE_LENGTH:]

            use_structured_replay = (
                use_native_tools and replay_thought_signatures and bool(structured_tool_history)
            )
            step_history = (
                self._compact_structured_history(
                    structured_tool_history,
                    threshold=self.history_compact_threshold,
                    item_chars=self.history_compact_item_chars,
                )
                if use_structured_replay
                else ()
            )
            step_system = system_native if use_native_tools else system_fallback
            if _step > 0 and newly_loaded_tools:
                step_system = self._append_system(
                    step_system,
                    f"[TOOL BARU AKTIF] Tool berikut baru saja dimuat dan sudah tersedia untuk dipanggil sekarang: {', '.join(newly_loaded_tools)}. "
                    "Jangan menyatakan tool belum tersedia; langsung panggil tool yang sesuai.",
                )
                newly_loaded_tools = []
            self._last_cumulative_tokens = cumulative_tokens
            _budget_used = max(0, cumulative_tokens - self._budget_baseline_tokens)
            if self.task_token_budget is not None and tool_steps and _budget_used >= int(self.task_token_budget * 0.80):
                step_system = self._append_system(step_system, "[ANGGARAN TOKEN HAMPIR HABIS] Hentikan pencarian tambahan dan segera susun jawaban final dari data yang sudah terkumpul.")
            elif self.max_steps >= 2 and _step == self.max_steps - 1 and tool_steps:
                step_system = self._append_system(
                    step_system,
                    "[LANGKAH TERAKHIR] Ini putaran tool terakhir. Hentikan pencarian tambahan dan "
                    "segera tuntaskan aksi utama yang diminta (mis. simpan/tulis file dengan data yang "
                    "sudah terkumpul) atau berikan jawaban final.",
                )
            if (
                self.preflight_token_limit is not None
                and use_structured_replay
                and len(step_history) > 1
            ):
                est_tokens = self._estimate_request_tokens(
                    request.message,
                    step_system,
                    tool_schemas if use_native_tools else (),
                    step_history,
                )
                if est_tokens > self.preflight_token_limit:
                    step_history = self._compact_structured_history(
                        list(step_history),
                        threshold=1,
                        item_chars=250,
                    )
            elif self.preflight_token_limit is not None and not use_structured_replay:
                active_schemas = tool_schemas if use_native_tools else ()
                if self._estimate_request_tokens(step_msg, step_system, active_schemas, ()) > self.preflight_token_limit:
                    overhead = self._estimate_request_tokens("", step_system, active_schemas, ())
                    budget = max(1_000, min(self.max_working_chars, int(max(300, self.preflight_token_limit - overhead) * 3.2)))
                    if tool_steps:
                        step_msg = compact_tool_working_message(request.message, tool_steps, max_chars=budget)
                    elif len(step_msg) > budget:
                        step_msg = step_msg[-budget:]
            step_req = replace(
                request,
                message=request.message if use_structured_replay else step_msg,
                system_instruction=step_system,
                tools=tool_schemas if use_native_tools else (),
                tool_history=tuple(step_history) if use_structured_replay else (),
            )
            try:
                last_response = await self.send_fn(step_req)
            except Exception as exc:
                err_low = str(exc).lower()
                is_transient = any(
                    tok in err_low
                    for tok in (
                        "503", "429", "502", "504",
                        "unavailable", "high demand", "overloaded",
                        "timeout", "timed out", "resource_exhausted",
                    )
                )
                if use_native_tools and not is_transient:
                    error_log.capture_error(exc, "agent.native_tool_fallback")
                    try:
                        if "tool choice is none" in err_low or "tool_use_failed" in err_low:
                            last_response = await self.send_fn(
                                replace(step_req, tools=tool_schemas, web_search=False)
                            )
                        else:
                            use_native_tools = False
                            fb_hint = (
                                system_fallback
                                + "\nPENTING: Jangan memanggil function calling native. "
                                "Jawab langsung atau tulis JSON tool_call sebagai teks biasa."
                            )
                            last_response = await self.send_fn(
                                replace(
                                    step_req,
                                    message=step_msg,
                                    system_instruction=fb_hint,
                                    tools=(),
                                    tool_history=(),
                                    web_search=False,
                                )
                            )
                    except Exception:
                        raise
                else:
                    raise

            _usage = getattr(last_response, "usage", None)
            if isinstance(_usage, dict) and (_usage.get("total_tokens") or _usage.get("prompt_tokens")):
                try:
                    _step_toks = int(_usage.get("total_tokens") or (int(_usage.get("prompt_tokens", 0)) + int(_usage.get("completion_tokens", 0))))
                except (TypeError, ValueError):
                    _step_toks = 0
            else:
                _step_toks = self._estimate_request_tokens(step_req.message, step_system, step_req.tools, step_req.tool_history) + (len(getattr(last_response, "content", "") or "") // 4)
            cumulative_tokens += max(0, _step_toks)
            native_calls = getattr(last_response, "tool_calls", ()) or ()
            if native_calls:
                calls_to_run = [
                    (
                        tc.name,
                        dict(tc.arguments or {}),
                        str(getattr(tc, "call_id", "") or ""),
                        getattr(tc, "thought_signature", None),
                    )
                    for tc in native_calls
                ]
                if any(isinstance(sig, str) and sig for _, _, _, sig in calls_to_run):
                    replay_thought_signatures = True
            else:
                parsed_list = parse_tool_calls(last_response.content, max_calls=self.max_calls_per_step + 1)
                if not parsed_list:
                    raw_txt = last_response.content or ""
                    _stripped_tc = _TOOL_CALL_FENCE_RE.sub("", raw_txt.strip()).lstrip()
                    has_broken_tc = _stripped_tc.lower().startswith("<tool_call") or (
                        _stripped_tc.startswith("{") and '"tool_call"' in _stripped_tc
                    )
                    if has_broken_tc and not malformed_tool_retry_used and _step + 1 < self.max_steps:
                        malformed_tool_retry_used = True
                        working_message = (
                            f"{working_message}\n\n"
                            "[SISTEM] JSON tool_call sebelumnya rusak atau tidak valid sehingga tidak dijalankan. "
                            "Kirim ulang satu kali dengan JSON tool_call yang valid (tanpa teks tambahan di dalamnya)."
                        )
                        continue
                    cleaned = sanitize_tool_leak(raw_txt)
                    if cleaned != raw_txt:
                        return replace(last_response, content=cleaned)
                    return last_response
                calls_to_run = [(p_name, p_args, "", None) for p_name, p_args in parsed_list]

            turn_calls: list[dict[str, Any]] = []
            turn_results: list[dict[str, Any]] = []
            for call_idx, (tool_name, arguments, call_id, thought_sig) in enumerate(calls_to_run):
                if call_idx >= self.max_calls_per_step:
                    tool_output = (
                        f"[CALL_LIMIT] Melebihi batas {self.max_calls_per_step} tool call paralel "
                        "pada satu putaran. Prioritaskan panggilan terpenting di putaran berikutnya "
                        "atau lanjutkan dengan hasil yang sudah terkumpul."
                    )
                else:
                    call_sig = self._normalize_call_signature(tool_name, arguments)
                    sig_key = f"{call_sig[0]}:{call_sig[1]}"
                    seen_calls[sig_key] = seen_calls.get(sig_key, 0) + 1
                    if call_sig == last_call_sig:
                        repeat_count += 1
                    else:
                        last_call_sig = call_sig
                        repeat_count = 0
                    if repeat_count >= 1 or seen_calls[sig_key] >= 2:
                        tool_output = (
                            f"[LOOP_BREAKER] Tool '{tool_name}' dipanggil berulang dengan argumen identik. "
                            "Gunakan hasil sebelumnya untuk melanjutkan langkah lain atau berikan jawaban final."
                        )
                    elif tool_name == "search_storage" and storage_search_count >= 2:
                        tool_output = (
                            "[STORAGE_SEARCH_LIMIT] Batas search_storage (2x) pada giliran ini tercapai. "
                            "Gunakan hasil yang sudah terkumpul, web_search untuk data terbaru, atau berikan jawaban final."
                        )
                    else:
                        if tool_name == "search_storage":
                            storage_search_count += 1
                        if self.on_tool_call is not None:
                            try:
                                self.on_tool_call(tool_name, arguments)
                            except Exception as exc:
                                error_log.capture_error(exc, "agent.on_tool_call_failed")
                        cache_key = (
                            f"{sig_key}|lim={self.tool_output_limits.get(tool_name, self.max_tool_output_chars)}"
                            if tool_name == "read_url"
                            else sig_key
                        )
                        if self.tool_cache is not None and tool_name in self.DEFAULT_CACHEABLE_TOOLS and cache_key in self.tool_cache:
                            tool_output = self.tool_cache[cache_key]
                        else:
                            is_web_mut = (
                                web_tainted or bool(getattr(self.taint_state, "web_tainted", False))
                            ) and (tool_name in self.mutating_tools)
                            # Baca ulang taint bersama: subagent paralel bisa mengubahnya.
                            is_priv_out = tool_name in OUTBOUND_TOOLS and (
                                private_tainted or bool(getattr(self.taint_state, "private_data_tainted", False))
                            )
                            # Memori di prompt + konten web: URL bisa membawa memori keluar.
                            is_mem_out = (
                                tool_name == "read_url"
                                and bool(getattr(self.taint_state, "memory_in_context", False))
                                and (web_tainted or bool(getattr(self.taint_state, "web_tainted", False)))
                            )
                            must_confirm = is_web_mut or is_priv_out or is_mem_out
                            if is_priv_out or is_mem_out:
                                confirm_reason = outbound_reason(tool_name)
                            elif is_web_mut:
                                confirm_reason = "peringatan: aksi mutasi setelah membaca konten web (risiko prompt injection)"
                            else:
                                confirm_reason = ""
                            tool_output = await self._execute_tool(tool_name, arguments, force_confirm=must_confirm, confirm_reason=confirm_reason)
                            if self.tool_cache is not None and tool_name in self.DEFAULT_CACHEABLE_TOOLS and not tool_output.startswith(("[TOOL_ERROR]", "[TOOL_DENIED]")):
                                self.tool_cache[cache_key] = tool_output
                        if tool_name == "muat_tool" and not tool_output.startswith(("[TOOL_ERROR]", "[TOOL_DENIED]")):
                            try:
                                _muat_payload = json.loads(tool_output)
                                if isinstance(_muat_payload, dict) and isinstance(_muat_payload.get("loaded"), list):
                                    for _lt in _muat_payload["loaded"]:
                                        if isinstance(_lt, str) and _lt and _lt not in newly_loaded_tools:
                                            newly_loaded_tools.append(_lt)
                            except Exception as exc:
                                error_log.capture_error(exc, "agent.muat_tool_parse_failed")
                        if not tool_output.startswith(("[TOOL_ERROR]", "[TOOL_DENIED]")):
                            if self.taint_state is not None and hasattr(self.taint_state, "mark_tool_used"):
                                self.taint_state.mark_tool_used(tool_name)
                            if tool_name in self.DEFAULT_WEB_READ_TOOLS:
                                web_tainted = True
                                self.used_web = True
                                _WEB_TAINT.set(True)
                            if tool_name in self.DEFAULT_PRIVATE_DATA_TAINT_TOOLS:
                                private_tainted = True
                        if (
                            tool_name in self.mutating_tools
                            and not tool_output.startswith(("[TOOL_ERROR]", "[TOOL_DENIED]"))
                        ):
                            seen_calls.clear()
                            last_call_sig = None
                            repeat_count = 0
                            if self.tool_cache is not None:
                                for _ck in [k for k in self.tool_cache if k.split(":", 1)[0] in self.DEFAULT_FILE_CACHE_TOOLS]:
                                    self.tool_cache.pop(_ck, None)
                tool_steps.append((
                    tool_name,
                    json.dumps(arguments, ensure_ascii=False),
                    tool_output,
                ))
                turn_calls.append({
                    "name": tool_name,
                    "arguments": dict(arguments),
                    "call_id": call_id,
                    "thought_signature": thought_sig,
                })
                turn_results.append({
                    "name": tool_name,
                    "call_id": call_id,
                    "output": tool_output,
                })

            if native_calls:
                structured_tool_history.append({
                    "calls": tuple(turn_calls),
                    "results": tuple(turn_results),
                })

            working_message = compact_tool_working_message(
                request.message,
                tool_steps,
                max_chars=self.max_working_chars,
            )
            self._last_cumulative_tokens = cumulative_tokens
            if self.task_token_budget is not None and max(0, cumulative_tokens - self._budget_baseline_tokens) >= self.task_token_budget:
                break

        todo_note = ""
        if self.todo_status_fn is not None:
            try:
                todo_note = (self.todo_status_fn() or "").strip()
            except Exception as exc:
                error_log.capture_error(exc, "agent.todo_status_failed")
                todo_note = ""
        if todo_note:
            final_msg = f"{working_message}\n\n[SISA RENCANA KERJA]\n{todo_note}\n\nBatas langkah tool tercapai padahal masih ada langkah rencana kerja yang belum selesai. Rangkum progres yang sudah tercapai, tampilkan daftar sisa langkah, dan tawarkan pengguna mengetik 'lanjutkan' untuk meneruskan proses tanpa memanggil tool lagi."
        else:
            final_msg = f"{working_message}\n\nBatas langkah tool tercapai. Berikan jawaban final terbaik untuk pengguna sekarang tanpa memanggil tool lagi."
        if len(final_msg) > ProviderRequest.MAX_MESSAGE_LENGTH:
            final_msg = final_msg[-ProviderRequest.MAX_MESSAGE_LENGTH:]
        final_req = replace(request, message=final_msg)
        final_resp = await (self.stream_final_fn(final_req) if self.stream_final_fn is not None else self.send_fn(final_req))
        cleaned = sanitize_tool_leak(final_resp.content)
        if cleaned != final_resp.content:
            return replace(final_resp, content=cleaned)
        return final_resp
