"""Loopback-only HTTP bridge exposing MNEMOS to CYHOEDDUSS-IMPERIUM.

Endpoints:
  GET  /health  -> ringkasan status MNEMOS (versi, state idle/busy, provider, model)
  POST /ask     -> jawaban terstruktur satu kali untuk AI Mandor IMPERIUM
  POST /chat    -> diskusi multi-turn kolaboratif (explainer-first) untuk jendela MNEMOS

Keamanan:
- Bind ketat ke 127.0.0.1 (default port 8791, bisa diubah via env IMPERIUM_BRIDGE_PORT).
- Opsional token lokal via env IMPERIUM_BRIDGE_TOKEN (header X-Imperium-Token).
- Tidak pernah mengeksekusi perintah shell; perintah hanya diekstrak sebagai saran.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import hmac
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

DEFAULT_BRIDGE_HOST = "127.0.0.1"
DEFAULT_BRIDGE_PORT = 8791
MAX_BODY_BYTES = 128 * 1024
MAX_HISTORY_TURNS = 16
MAX_TURN_CHARS = 3000

_EXPLAINER_SYSTEM_PROMPT = (
    "Kamu adalah CYHOEDDUSS-MNEMOS yang terhubung langsung ke lingkungan kerja "
    "CYHOEDDUSS-IMPERIUM. Berdiskusilah dengan Partner dalam Bahasa Indonesia secara "
    "jujur, tenang, dan kolaboratif. Jangan hanya melempar perintah atau solusi mentah: "
    "jelaskan singkat (1) apa yang sedang terjadi, (2) alasan kenapa solusi/pendekatan "
    "tersebut dipilih, dan (3) efek samping atau risiko yang perlu diperhatikan sebelum "
    "dijalankan. Jika menyarankan perintah terminal, tulis di blok kode ```bash yang rapi "
    "dan ringkas agar Partner bisa meninjau, menempel ke Command Bar, atau bertanya lebih "
    "jauh terlebih dahulu. Jangan mengasumsikan perintah sudah dijalankan."
)

_CMD_BLOCK_RE = re.compile(r"```(?:bash|sh|shell)?\s*\n([^`]+?)```", re.IGNORECASE)


def _extract_suggested_commands(text: str, limit: int = 5) -> list[str]:
    if not text:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for match in _CMD_BLOCK_RE.finditer(text):
        for raw_line in match.group(1).splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line not in seen:
                seen.add(line)
                out.append(line[:400])
                if len(out) >= limit:
                    return out
    return out


def _format_context_block(context: dict[str, Any] | None) -> str:
    if not isinstance(context, dict):
        return ""
    parts: list[str] = []
    folder = context.get("folder")
    if isinstance(folder, dict) and folder.get("path") is not None:
        loc = f"/workspace/{folder['path']}" if folder.get("path") else "/workspace"
        parts.append(
            f"Folder aktif: {loc} ({folder.get('dirs', 0)} folder, {folder.get('files', 0)} file)"
        )
        sample = folder.get("sample")
        if isinstance(sample, list) and sample:
            parts.append("Contoh isi: " + ", ".join(str(x) for x in sample[:8]))
    tail = str(context.get("terminal_tail") or "").strip()
    if tail:
        parts.append(f"Ekor terminal terakhir:\n{tail[-3000:]}")
    active_file = context.get("active_file")
    if isinstance(active_file, dict) and active_file.get("path"):
        snippet = str(active_file.get("snippet") or "")[:2000]
        parts.append(f"File editor ({active_file['path']}):\n{snippet}")
    last_bk = context.get("last_bengkel")
    if isinstance(last_bk, dict) and last_bk.get("tool"):
        summary = str(last_bk.get("summary") or "")[:800]
        parts.append(f"Hasil Bengkel terakhir ({last_bk['tool']}): {summary}")
    return "\n\n".join(parts)


def _format_history_transcript(history: Any) -> list[dict[str, str]]:
    if not isinstance(history, list):
        return []
    cleaned: list[dict[str, str]] = []
    for item in history[-MAX_HISTORY_TURNS:]:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "").strip().lower()
        if role not in ("user", "assistant"):
            continue
        content = str(item.get("content") or "").strip()[:MAX_TURN_CHARS]
        if not content:
            continue
        cleaned.append({"role": role, "content": content})
    return cleaned


def _build_prompt(
    message: str,
    context: dict[str, Any] | None,
    history: list[dict[str, str]],
) -> str:
    sections: list[str] = []
    ctx_block = _format_context_block(context)
    if ctx_block:
        sections.append(f"[Konteks IMPERIUM]\n{ctx_block}")
    if history:
        lines = []
        for turn in history:
            speaker = "Partner" if turn["role"] == "user" else "MNEMOS"
            lines.append(f"{speaker}: {turn['content']}")
        sections.append("[Riwayat Diskusi]\n" + "\n".join(lines))
    sections.append(f"[Pesan Partner]\n{message}")
    return "\n\n".join(sections)


def _default_version() -> str:
    try:
        from importlib.metadata import version

        return version("cyhoedduss")
    except Exception:
        return "4.2.0"


def _make_core_runner(core: Any, model: str = "") -> Callable[[str, str, list[dict[str, str]]], dict[str, Any]]:
    from cyhoedduss.models import ProviderRequest

    def _run(message: str, system_instruction: str, history: list[dict[str, str]]) -> dict[str, Any]:
        del history  # Sudah terformat rapi di dalam message oleh _build_prompt
        req_model = model or getattr(core, "default_model", "") or "default"
        request = ProviderRequest(
            message=message,
            model=req_model,
            system_instruction=system_instruction,
        )
        resp = asyncio.run(core.send_default(request))
        return {
            "reply": str(resp.content or "").strip(),
            "provider": str(resp.provider or ""),
            "model": str(resp.model or req_model),
        }

    return _run


class ImperiumBridgeServer:
    """Thread-safe loopback HTTP bridge for CYHOEDDUSS-IMPERIUM."""

    def __init__(
        self,
        *,
        core: Any = None,
        ask_fn: Callable[[str, str, list[dict[str, str]]], dict[str, Any]] | None = None,
        status_fn: Callable[[], dict[str, Any]] | None = None,
        models_fn: Callable[[], dict[str, Any]] | None = None,
        stream_fn: Callable[[str, str, list[dict[str, str]], str, str, Callable[[str], None]], dict[str, Any]] | None = None,
        audit_fn: Callable[[str, str, str, str, bool, float], dict[str, Any]] | None = None,
        vault_status_fn: Callable[[], bool] | None = None,
        unlock_fn: Callable[[str], None] | None = None,
        lock_fn: Callable[[], None] | None = None,
        shutdown_fn: Callable[[], None] | None = None,
        host: str = DEFAULT_BRIDGE_HOST,
        port: int | None = None,
        token: str | None = None,
        version: str | None = None,
    ) -> None:
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("ImperiumBridgeServer hanya boleh bind ke loopback.")
        self.host = host
        if port is None:
            raw_port = os.environ.get("IMPERIUM_BRIDGE_PORT", "").strip()
            port = int(raw_port) if raw_port.isdigit() else DEFAULT_BRIDGE_PORT
        self.port = port
        self.token = (token if token is not None else os.environ.get("IMPERIUM_BRIDGE_TOKEN", "")).strip()
        self.version = version or _default_version()
        self._core = core
        self._ask_fn = ask_fn or (_make_core_runner(core) if core is not None else None)
        self._status_fn = status_fn
        self._models_fn = models_fn
        self._stream_fn = stream_fn
        self._audit_fn = audit_fn
        self._vault_status_fn = vault_status_fn
        self._unlock_fn = unlock_fn
        self._lock_fn = lock_fn
        self._shutdown_fn = shutdown_fn
        self._busy_lock = threading.Lock()
        self._active_requests = 0
        self._stop_lock = threading.Lock()
        self._stopped = False
        self._thread: threading.Thread | None = None
        self._server = ThreadingHTTPServer((self.host, self.port), self._build_handler())
        self._server.daemon_threads = True

    @property
    def address(self) -> tuple[str, int]:
        h, p = self._server.server_address[:2]
        return str(h), int(p)

    @property
    def url(self) -> str:
        h, p = self.address
        return f"http://{h}:{p}"

    def _is_busy(self) -> bool:
        with self._busy_lock:
            return self._active_requests > 0

    def _is_vault_unlocked(self) -> bool:
        if callable(self._vault_status_fn):
            try:
                return bool(self._vault_status_fn())
            except Exception:
                return False
        return True

    def _build_status(self) -> dict[str, Any]:
        providers: list[str] = []
        active_provider = ""
        active_model = ""
        if callable(self._status_fn):
            extra = self._status_fn() or {}
            providers = list(extra.get("providers") or [])
            active_provider = str(extra.get("provider") or "")
            active_model = str(extra.get("model") or "")
        elif self._core is not None:
            try:
                providers = list(self._core.list_providers())
            except Exception:
                providers = []
            router = getattr(self._core, "provider_router", None)
            active_provider = str(getattr(router, "default_provider_id", "") or (providers[0] if providers else ""))
        vault_open = self._is_vault_unlocked()
        if self._ask_fn is None:
            st_val = "offline"
            det = "Handler AI belum terhubung"
        elif not vault_open:
            st_val = "locked"
            det = "Vault terkunci — buka manual dari IMPERIUM"
        elif self._is_busy():
            st_val = "busy"
            det = "Sedang memproses diskusi"
        else:
            st_val = "idle"
            det = "Siap berdiskusi"
        return {
            "ok": True,
            "service": "mnemos",
            "version": self.version,
            "online": self._ask_fn is not None,
            "loaded": self._ask_fn is not None and vault_open,
            "vault_unlocked": vault_open,
            "state": st_val,
            "provider": active_provider,
            "model": active_model,
            "providers": providers,
            "detail": det,
        }

    def _get_models_catalog(self) -> dict[str, Any]:
        if callable(self._models_fn):
            try:
                raw = self._models_fn() or {}
            except Exception:
                raw = {}
        else:
            providers_raw: list[str] = []
            if self._core is not None:
                try:
                    providers_raw = list(self._core.list_providers())
                except Exception:
                    providers_raw = []
            raw = {
                "providers": [{"id": p, "models": [], "is_gemini": "gemini" in p.lower()} for p in providers_raw],
                "active_provider": providers_raw[0] if providers_raw else "",
                "active_model": "",
            }
        provs = raw.get("providers") if isinstance(raw.get("providers"), list) else []
        norm_provs: list[dict[str, Any]] = []
        gemini_models: list[str] = []
        preferred = ""
        for item in provs:
            if isinstance(item, str):
                pid = item.strip()
                models: list[str] = []
                is_gem = "gemini" in pid.lower()
            elif isinstance(item, dict):
                pid = str(item.get("id") or "").strip()
                models = [str(m).strip() for m in (item.get("models") or []) if str(m).strip()]
                is_gem = bool(item.get("is_gemini", "gemini" in pid.lower()))
            else:
                continue
            if not pid:
                continue
            if is_gem and not preferred:
                preferred = pid
            if is_gem:
                for m in models:
                    if m not in gemini_models:
                        gemini_models.append(m)
            norm_provs.append({"id": pid, "models": models, "is_gemini": is_gem})
        active_prov = str(raw.get("active_provider") or "")
        active_model = str(raw.get("active_model") or "")
        if not preferred:
            preferred = active_prov or (norm_provs[0]["id"] if norm_provs else "")
        return {
            "ok": True,
            "preferred_provider": preferred,
            "active_provider": active_prov,
            "active_model": active_model,
            "gemini_models": gemini_models,
            "providers": norm_provs,
        }

    def _resolve_target(self, requested_provider: str = "", requested_model: str = "") -> tuple[str, str]:
        cat = self._get_models_catalog()
        prov = requested_provider.strip()
        model = requested_model.strip()
        if not prov:
            prov = cat["preferred_provider"] or cat["active_provider"]
        if not model:
            if prov == cat["active_provider"] and cat["active_model"]:
                model = cat["active_model"]
            elif "gemini" in prov.lower() and cat["gemini_models"]:
                model = cat["gemini_models"][0]
            else:
                for p in cat["providers"]:
                    if p["id"] == prov and p["models"]:
                        model = p["models"][0]
                        break
        return prov, model

    def _invoke_ai_stream(
        self,
        message: str,
        context: dict[str, Any] | None,
        history: list[dict[str, str]],
        system_instruction: str,
        provider: str,
        model: str,
        on_chunk: Callable[[str], None],
    ) -> dict[str, Any]:
        prompt = _build_prompt(message, context, history)
        sel_prov, sel_model = self._resolve_target(provider, model)
        if self._stream_fn is not None:
            with self._busy_lock:
                self._active_requests += 1
            try:
                res = self._stream_fn(prompt, system_instruction, history, sel_prov, sel_model, on_chunk)
            finally:
                with self._busy_lock:
                    self._active_requests = max(0, self._active_requests - 1)
            if not isinstance(res, dict):
                res = {"reply": str(res or "")}
            reply = str(res.get("reply") or "").strip()
            return {
                "reply": reply,
                "provider": str(res.get("provider") or sel_prov),
                "model": str(res.get("model") or sel_model),
            }
        res = self._invoke_ai(message, context, history, system_instruction, provider=sel_prov, model=sel_model)
        if res["reply"]:
            on_chunk(res["reply"])
        return res

    def _run_audit(
        self,
        query: str,
        targets: list[dict[str, str]],
        system_instruction: str,
        web_search: bool,
        timeout_s: float,
        synthesize: bool,
    ) -> dict[str, Any]:
        cat = self._get_models_catalog()
        resolved_targets: list[tuple[str, str]] = []
        if targets:
            for t in targets:
                p = str(t.get("provider") or "").strip()
                m = str(t.get("model") or "").strip()
                if p:
                    resolved_targets.append(self._resolve_target(p, m))
        else:
            for p in cat["providers"]:
                pid = p["id"]
                if pid == "deepseek_web":
                    continue
                m = p["models"][0] if p["models"] else (cat["active_model"] if pid == cat["active_provider"] else "")
                resolved_targets.append((pid, m))

        if not resolved_targets:
            raise RuntimeError("Tidak ada provider aktif yang tersedia untuk audit.")

        audit_sys = system_instruction or (
            "Lakukan audit fakta dan analisis singkat, objektif, dan terstruktur dalam Bahasa Indonesia. "
            "Sebutkan sudut pandang utama, ketidakpastian, dan sumber bila tersedia."
        )

        def _call_one(prov: str, model: str) -> dict[str, Any]:
            t0 = time.monotonic()
            try:
                if self._audit_fn is not None:
                    out = self._audit_fn(query, audit_sys, prov, model, web_search, timeout_s)
                else:
                    out = self._invoke_ai(query, None, [], audit_sys, provider=prov, model=model)
                elapsed = int((time.monotonic() - t0) * 1000)
                return {
                    "provider": str(out.get("provider") or prov),
                    "model": str(out.get("model") or model),
                    "ok": True,
                    "content": str(out.get("reply") or out.get("content") or "").strip(),
                    "sources": list(out.get("sources") or []),
                    "error": "",
                    "elapsed_ms": elapsed,
                }
            except Exception as exc:
                elapsed = int((time.monotonic() - t0) * 1000)
                return {
                    "provider": prov,
                    "model": model,
                    "ok": False,
                    "content": "",
                    "sources": [],
                    "error": str(exc)[:300],
                    "elapsed_ms": elapsed,
                }

        with self._busy_lock:
            self._active_requests += 1
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(resolved_targets), 8)) as ex:
                futs = [ex.submit(_call_one, p, m) for p, m in resolved_targets]
                results = [f.result() for f in futs]
        finally:
            with self._busy_lock:
                self._active_requests = max(0, self._active_requests - 1)

        synthesis: dict[str, Any] | None = None
        ok_items = [r for r in results if r["ok"] and r["content"]]
        if synthesize and ok_items:
            syn_prov, syn_model = self._resolve_target("", "")
            blocks = [f"### {r['provider']} ({r['model']})\n{r['content'][:2500]}" for r in ok_items]
            syn_prompt = (
                f"Topik audit: {query}\n\n"
                "Berikut hasil pencarian independen dari beberapa provider:\n\n"
                + "\n\n".join(blocks)
                + "\n\nBuat rangkuman sintesis yang jernih dalam Bahasa Indonesia: "
                "poin kesepakatan, perbedaan/konflik klaim, dan kesimpulan praktis."
            )
            try:
                syn_res = self._invoke_ai(
                    syn_prompt,
                    None,
                    [],
                    "Kamu adalah editor sintesis objektif. Rangkum hanya dari laporan yang diberikan.",
                    provider=syn_prov,
                    model=syn_model,
                )
                synthesis = {
                    "ok": True,
                    "provider": syn_res["provider"] or syn_prov,
                    "model": syn_res["model"] or syn_model,
                    "content": syn_res["reply"],
                }
            except Exception as exc:
                synthesis = {"ok": False, "provider": syn_prov, "model": syn_model, "content": "", "error": str(exc)[:300]}

        return {
            "ok": True,
            "query": query,
            "total_targets": len(resolved_targets),
            "succeeded": len(ok_items),
            "results": results,
            "synthesis": synthesis,
        }

    def _invoke_ai(
        self,
        message: str,
        context: dict[str, Any] | None,
        history: list[dict[str, str]],
        system_instruction: str,
        *,
        provider: str = "",
        model: str = "",
    ) -> dict[str, Any]:
        if self._ask_fn is None:
            raise RuntimeError("Handler AI MNEMOS belum terhubung")
        prompt = _build_prompt(message, context, history)
        sel_prov, sel_model = self._resolve_target(provider, model)
        with self._busy_lock:
            self._active_requests += 1
        try:
            try:
                result = self._ask_fn(prompt, system_instruction, history, sel_prov, sel_model)
            except TypeError:
                result = self._ask_fn(prompt, system_instruction, history)
        finally:
            with self._busy_lock:
                self._active_requests = max(0, self._active_requests - 1)
        if not isinstance(result, dict):
            result = {"reply": str(result or "")}
        reply = str(result.get("reply") or result.get("answer") or "").strip()
        if not reply:
            raise RuntimeError("MNEMOS tidak mengembalikan isi jawaban.")
        return {
            "reply": reply,
            "provider": str(result.get("provider") or ""),
            "model": str(result.get("model") or ""),
        }

    def _build_handler(self):
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_json(self, code: int, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)

            def _check_auth(self) -> bool:
                if not bridge.token:
                    return True
                supplied = (self.headers.get("X-Imperium-Token") or "").strip()
                return bool(supplied) and hmac.compare_digest(supplied, bridge.token)

            def _read_json(self) -> dict[str, Any]:
                raw_len = self.headers.get("Content-Length", "0")
                try:
                    length = int(raw_len)
                except ValueError as exc:
                    raise ValueError("Content-Length tidak valid") from exc
                if length < 0 or length > MAX_BODY_BYTES:
                    raise ValueError("Ukuran payload melebihi batas")
                if length == 0:
                    return {}
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(body, dict):
                    raise ValueError("Payload JSON harus objek")
                return body

            def do_GET(self) -> None:
                path = self.path.split("?", 1)[0]
                if path == "/health":
                    self._send_json(200, bridge._build_status())
                    return
                if path == "/models":
                    if not self._check_auth():
                        self._send_json(401, {"ok": False, "error": "Token bridge tidak valid"})
                        return
                    self._send_json(200, bridge._get_models_catalog())
                    return
                self._send_json(404, {"ok": False, "error": "Endpoint tidak ditemukan"})

            def do_POST(self) -> None:
                path = self.path.split("?", 1)[0]
                if not self._check_auth():
                    self._send_json(401, {"ok": False, "error": "Token bridge tidak valid"})
                    return
                try:
                    body = self._read_json()
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                    return

                if path == "/vault/unlock":
                    if bridge._unlock_fn is None:
                        self._send_json(501, {"ok": False, "error": "Fitur buka vault tidak tersedia di mode ini"})
                        return
                    passphrase = str(body.get("passphrase") or "")
                    if not passphrase:
                        self._send_json(400, {"ok": False, "error": "Passphrase wajib diisi"})
                        return
                    try:
                        bridge._unlock_fn(passphrase)
                    except Exception:
                        time.sleep(1.0)
                        self._send_json(403, {"ok": False, "vault_unlocked": False, "error": "Passphrase Vault tidak cocok atau gagal membuka Vault."})
                        return
                    self._send_json(200, {"ok": True, "vault_unlocked": True})
                    return

                if path == "/vault/lock":
                    if bridge._lock_fn is not None:
                        try:
                            bridge._lock_fn()
                        except Exception as exc:
                            self._send_json(500, {"ok": False, "error": str(exc)})
                            return
                    self._send_json(200, {"ok": True, "vault_unlocked": False})
                    return

                if path == "/shutdown":
                    self._send_json(200, {"ok": True, "message": "MNEMOS Bridge dimatikan"})
                    def _do_shutdown() -> None:
                        time.sleep(0.15)
                        if callable(bridge._shutdown_fn):
                            bridge._shutdown_fn()
                        else:
                            bridge.stop()
                    threading.Thread(target=_do_shutdown, daemon=True).start()
                    return

                if path in ("/ask", "/chat", "/chat/stream", "/audit") and not bridge._is_vault_unlocked():
                    self._send_json(423, {"ok": False, "vault_unlocked": False, "error": "Vault MNEMOS masih terkunci."})
                    return

                if path == "/ask":
                    question = str(body.get("question") or "").strip()
                    if not question:
                        self._send_json(400, {"ok": False, "error": "Pertanyaan kosong"})
                        return
                    try:
                        res = bridge._invoke_ai(question, body, [], _EXPLAINER_SYSTEM_PROMPT)
                    except RuntimeError as exc:
                        self._send_json(503, {"ok": False, "error": str(exc)})
                        return
                    except Exception as exc:
                        self._send_json(500, {"ok": False, "error": str(exc)})
                        return
                    cmds = _extract_suggested_commands(res["reply"], limit=3)
                    actions = [
                        {"type": "terminal", "label": f"Tempel: {c[:32]}", "command": c}
                        for c in cmds
                    ]
                    self._send_json(200, {
                        "ok": True,
                        "answer": res["reply"],
                        "findings": [],
                        "actions": actions,
                        "provider": res["provider"],
                        "model": res["model"],
                    })
                    return

                if path == "/chat":
                    message = str(body.get("message") or "").strip()
                    if not message:
                        self._send_json(400, {"ok": False, "error": "Pesan kosong"})
                        return
                    session_id = str(body.get("session_id") or "").strip()[:64]
                    history = _format_history_transcript(body.get("history"))
                    context = body.get("context") if isinstance(body.get("context"), dict) else None
                    try:
                        req_prov = str(body.get("provider") or "").strip()
                        req_model = str(body.get("model") or "").strip()
                        res = bridge._invoke_ai(message, context, history, _EXPLAINER_SYSTEM_PROMPT, provider=req_prov, model=req_model)
                    except RuntimeError as exc:
                        self._send_json(503, {"ok": False, "error": str(exc)})
                        return
                    except Exception as exc:
                        self._send_json(500, {"ok": False, "error": str(exc)})
                        return
                    cmds = _extract_suggested_commands(res["reply"], limit=5)
                    self._send_json(200, {
                        "ok": True,
                        "session_id": session_id,
                        "reply": res["reply"],
                        "suggested_commands": cmds,
                        "provider": res["provider"],
                        "model": res["model"],
                    })
                    return

                if path == "/chat/stream":
                    message = str(body.get("message") or "").strip()
                    if not message:
                        self._send_json(400, {"ok": False, "error": "Pesan kosong"})
                        return
                    session_id = str(body.get("session_id") or "").strip()[:64]
                    history = _format_history_transcript(body.get("history"))
                    context = body.get("context") if isinstance(body.get("context"), dict) else None
                    req_prov = str(body.get("provider") or "").strip()
                    req_model = str(body.get("model") or "").strip()

                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Connection", "close")
                    self.end_headers()

                    def _emit(evt: dict[str, Any]) -> None:
                        data = json.dumps(evt, ensure_ascii=False)
                        self.wfile.write(f"data: {data}\n\n".encode("utf-8"))
                        self.wfile.flush()

                    full_chunks: list[str] = []

                    def _on_chunk(chunk: str) -> None:
                        if not chunk:
                            return
                        s = str(chunk)
                        full_chunks.append(s)
                        try:
                            _emit({"type": "chunk", "text": s})
                        except (BrokenPipeError, ConnectionResetError):
                            pass

                    try:
                        res = bridge._invoke_ai_stream(
                            message, context, history, _EXPLAINER_SYSTEM_PROMPT, req_prov, req_model, _on_chunk
                        )
                        final_reply = res["reply"] or "".join(full_chunks).strip()
                        cmds = _extract_suggested_commands(final_reply, limit=5)
                        _emit({
                            "type": "done",
                            "ok": True,
                            "session_id": session_id,
                            "reply": final_reply,
                            "suggested_commands": cmds,
                            "provider": res["provider"],
                            "model": res["model"],
                        })
                    except Exception as exc:
                        try:
                            _emit({"type": "error", "error": str(exc)[:300]})
                        except (BrokenPipeError, ConnectionResetError):
                            pass
                    return

                if path == "/audit":
                    query = str(body.get("query") or "").strip()
                    if not query:
                        self._send_json(400, {"ok": False, "error": "Topik audit kosong"})
                        return
                    targets = body.get("targets") if isinstance(body.get("targets"), list) else []
                    sys_inst = str(body.get("system_instruction") or "").strip()
                    web_search = bool(body.get("web_search", True))
                    synthesize = bool(body.get("synthesize", True))
                    try:
                        timeout_s = max(5.0, min(60.0, float(body.get("timeout_s", 25.0))))
                    except (TypeError, ValueError):
                        timeout_s = 25.0
                    try:
                        res = bridge._run_audit(query, targets, sys_inst, web_search, timeout_s, synthesize)
                    except RuntimeError as exc:
                        self._send_json(503, {"ok": False, "error": str(exc)})
                        return
                    except Exception as exc:
                        self._send_json(500, {"ok": False, "error": str(exc)})
                        return
                    self._send_json(200, res)
                    return

                self._send_json(404, {"ok": False, "error": "Endpoint tidak ditemukan"})

        return Handler

    def start(self) -> str:
        if self._thread is not None:
            raise RuntimeError("ImperiumBridgeServer sudah berjalan.")
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="mnemos-imperium-bridge",
            daemon=True,
        )
        self._thread.start()
        return self.url

    def stop(self) -> None:
        with self._stop_lock:
            if self._stopped:
                return
            self._stopped = True
        if self._thread is not None:
            self._server.shutdown()
            self._thread.join(timeout=3)
        self._server.server_close()

    def __enter__(self) -> "ImperiumBridgeServer":
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.stop()


def start_imperium_bridge(core: Any, **kwargs: Any) -> ImperiumBridgeServer:
    """Create and start the loopback bridge for IMPERIUM."""
    bridge = ImperiumBridgeServer(core=core, **kwargs)
    bridge.start()
    return bridge
