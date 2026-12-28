import asyncio
import threading
"""Minimal secure Telegram Bot API client using httpx."""

import re

import httpx

from ..errors import CyhoeddussError
from ..providers.transport import create_secure_ssl_context
from .conversation_ui import markdown_to_telegram_html, split_telegram_message


_TOKEN_PATTERN = re.compile(r"^\d{5,20}:[A-Za-z0-9_-]{20,128}$")

DEFAULT_TELEGRAM_COMMANDS = (
    ("start", "Menu utama & status bot"),
    ("new", "Mulai sesi percakapan baru"),
    ("status", "Status koneksi, provider & model"),
    ("logs", "Ringkasan log error terbaru"),
    ("history_list", "Daftar & kelola riwayat sesi"),
    ("storage", "Daftar & kirim file storage"),
    ("ingat_daftar", "Lihat memori jangka panjang tersimpan"),
    ("help", "Bantuan & semua perintah"),
    ("search_engine", "Cek atau ganti engine Web Search"),
)

_EXACT_COMMAND_MAP = {
    "/provider": "/provider list",
    "/provider_list": "/provider list",
    "/provider_memory_status": "/provider memory status",
    "/provider_memory_on": "/provider memory on",
    "/provider_memory_off": "/provider memory off",
    "/provider_auth_anonymous": "/provider auth anonymous",
    "/provider_auth_api_key": "/provider auth api_key",
    "/model": "/model list",
    "/model_list": "/model list",
    "/model_refresh": "/model refresh",
    "/search_status": "/search status",
    "/search_off": "/search off",
    "/search_engine": "/search engine",
    "/ingat_daftar": "/ingat daftar",
    "/ingat_on": "/ingat on",
    "/ingat_off": "/ingat off",
    "/persona": "/persona address",
    "/persona_list": "/persona list",
    "/persona_address": "/persona address",
    "/persona_address_reset": "/persona address reset",
    "/history": "/history list",
    "/history_list": "/history list",
    "/vault": "/vault status",
    "/vault_status": "/vault status",
    "/vault_list": "/vault list",
    "/ds_search_on": "/ds-search on",
    "/ds_search_off": "/ds-search off",
    "/ds_thinking_on": "/ds-thinking on",
    "/ds_thinking_off": "/ds-thinking off",
    "/ds_status": "/ds-status",
    "/project": "/project",
    "/project_list": "/project list",
    "/project_clear": "/project clear",
    "/agent": "/agent status",
    "/agent_on": "/agent on",
    "/agent_off": "/agent off",
    "/agent_status": "/agent status",
    "/skill": "/skill list",
    "/skill_list": "/skill list",
    "/skill_clear": "/skill clear",
    "/skill_pending": "/skill pending",
    "/skill_nudge": "/skill nudge status",
    "/skill_nudge_on": "/skill nudge on",
    "/skill_nudge_off": "/skill nudge off",
    "/schedule": "/schedule list",
    "/schedule_list": "/schedule list",
    "/schedule_tick": "/schedule tick",
    "/storage": "/storage list",
    "/storage_list": "/storage list",
    "/storage_info": "/storage info",
    "/storage_access_on": "/storage access on",
    "/storage_access_off": "/storage access off",
    "/storage_access_status": "/storage access status",
    "/proot": "/proot list",
    "/proot_list": "/proot list",
    "/proot_clean_all": "/proot clean --all",
    "/proot_clean_inbox": "/proot clean --inbox",
    "/proot_rebaseline": "/proot rebaseline",
    "/python": "/python status",
    "/python_on": "/python on",
    "/python_off": "/python off",
    "/python_status": "/python status",
}

_ARG_COMMAND_MAP = {
    "/provider_select": ("/provider select", "Contoh: /provider_select gemini"),
    "/model_select": ("/model select", "Contoh: /model_select gpt-5"),
    "/ingat_edit": ("/ingat edit", "Contoh: /ingat_edit 1 isi baru"),
    "/ingat_hapus": ("/ingat hapus", "Contoh: /ingat_hapus 1"),
    "/ingat_pulihkan": ("/ingat pulihkan", "Contoh: /ingat_pulihkan 1"),
    "/persona_address": ("/persona address", None),
    "/history_show": ("/history show", "Contoh: /history_show 1"),
    "/history_continue": ("/history continue", "Contoh: /history continue 1"),
    "/history_delete": ("/history delete", "Contoh: /history_delete 1"),
    "/history_rename": ("/history rename", "Contoh: /history rename 1 Judul Baru"),
    "/history_search": ("/history search", "Contoh: /history search kata kunci"),
    "/project_create": ("/project create", "Contoh: /project_create Nama|Tujuan"),
    "/project_select": ("/project select", "Contoh: /project_select 1"),
    "/project_decide": ("/project decide", "Contoh: /project_decide Pakai SQLite"),
    "/project_task": ("/project task", "Contoh: /project_task Tambah unit test"),
    "/project_done": ("/project done", "Contoh: /project_done 1"),
    "/project_ask": ("/project ask", "Contoh: /project_ask Cek API limit?"),
    "/project_resolve": ("/project resolve", "Contoh: /project_resolve 1"),
    "/project_delete": ("/project delete", "Contoh: /project_delete 1"),
    "/persona_select": ("/persona select", "Contoh: /persona_select 1"),
    "/persona_delete": ("/persona delete", "Contoh: /persona_delete 1"),
    "/skill_show": ("/skill show", "Contoh: /skill_show 1"),
    "/skill_use": ("/skill use", "Contoh: /skill_use 1"),
    "/skill_create": ("/skill create", "Contoh: /skill_create Nama|Deskripsi|Isi"),
    "/skill_approve": ("/skill approve", "Contoh: /skill_approve 1"),
    "/skill_reject": ("/skill reject", "Contoh: /skill_reject 1"),
    "/skill_delete": ("/skill delete", "Contoh: /skill_delete 1"),
    "/schedule_add": ("/schedule add", "Contoh: /schedule_add cek|daily@07:00|Ringkas berita"),
    "/schedule_run": ("/schedule run", "Contoh: /schedule run 1"),
    "/schedule_pause": ("/schedule pause", "Contoh: /schedule_pause 1"),
    "/schedule_resume": ("/schedule resume", "Contoh: /schedule resume 1"),
    "/schedule_delete": ("/schedule delete", "Contoh: /schedule delete 1"),
    "/proot_import": ("/proot import", "Contoh: /proot_import data.csv"),
    "/proot_export": ("/proot export", "Contoh: /proot_export run_1234abcd hasil.txt"),
    "/proot_clean": ("/proot clean", "Contoh: /proot_clean run_1234abcd | --all | --inbox"),
}

_TERMINAL_ONLY_VAULT_SUBCOMMANDS = frozenset({
    "init",
    "unlock",
    "add",
    "remove",
})


def translate_telegram_command(text):
    """Normalize Telegram slash command aliases into CYHOEDDUSS commands.

    Returns (command_line, immediate_reply). When immediate_reply is not None,
    the caller should send that message directly without invoking handle_line.
    """
    cleaned = str(text or "").strip()
    if not cleaned.startswith("/"):
        return cleaned, None

    parts = cleaned.split(maxsplit=1)
    head = parts[0]
    rest = parts[1].strip() if len(parts) > 1 else ""

    if "@" in head:
        head = head.split("@", 1)[0]

    lowered_head = head.lower()

    if lowered_head in ("/vault_init", "/vault_unlock", "/vault_add", "/vault_remove"):
        return None, (
            "Untuk keamanan passphrase dan API key, perintah Vault tersebut "
            "hanya dijalankan langsung di terminal Termux."
        )

    if lowered_head == "/vault" and rest:
        sub = rest.split(maxsplit=1)[0].lower()
        if sub in _TERMINAL_ONLY_VAULT_SUBCOMMANDS:
            return None, (
                "Untuk keamanan passphrase dan API key, perintah Vault tersebut "
                "hanya dijalankan langsung di terminal Termux."
            )

    if lowered_head in _ARG_COMMAND_MAP:
        target, usage_hint = _ARG_COMMAND_MAP[lowered_head]
        if rest:
            return f"{target} {rest}", None
        if usage_hint is None:
            return target, None
        return None, f"Perintah ini butuh argumen. {usage_hint}"

    if lowered_head == "/storage" and rest:
        return f"/storage {rest}", None

    if lowered_head == "/skill_nudge" and rest:
        return f"/skill nudge {rest}", None

    if lowered_head in _EXACT_COMMAND_MAP:
        mapped = _EXACT_COMMAND_MAP[lowered_head]
        return (f"{mapped} {rest}" if rest else mapped), None

    return (f"{head} {rest}" if rest else head), None


class TelegramBotError(CyhoeddussError):
    """Raised when Telegram Bot API communication or validation fails."""


_io_loop = None
_io_lock = threading.Lock()


async def _on_io_loop(coro):
    """Jalankan I/O HTTP di satu loop tetap agar keep-alive bertahan antar asyncio.run()."""
    global _io_loop
    with _io_lock:
        if _io_loop is None:
            _io_loop = asyncio.new_event_loop()
            threading.Thread(
                target=_io_loop.run_forever, name="cyhoedduss-telegram-io", daemon=True
            ).start()
    return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(coro, _io_loop))


class TelegramBotClient:
    """Async long-polling client for Telegram Bot API."""

    BASE_URL = "https://api.telegram.org"

    def __init__(self, token, *, transport=None, request_timeout=35.0):
        if not isinstance(token, str) or not _TOKEN_PATTERN.fullmatch(
            token.strip()
        ):
            raise TelegramBotError(
                "Format token Bot Telegram tidak valid."
            )
        self._token = token.strip()
        self._transport = transport
        self._request_timeout = request_timeout
        self._cached_client = None
        self._cached_loop = None

    def _endpoint(self, method):
        return f"{self.BASE_URL}/bot{self._token}/{method}"

    def _build_client(self, timeout):
        kwargs = {
            "timeout": timeout,
            "follow_redirects": False,
            "trust_env": False,
            "limits": httpx.Limits(max_keepalive_connections=4, keepalive_expiry=60.0),
        }
        if self._transport is not None:
            kwargs["transport"] = self._transport
        else:
            kwargs["verify"] = create_secure_ssl_context()
        return httpx.AsyncClient(**kwargs)

    async def _request(self, method, payload, timeout):
        client = self._get_loop_client()
        if payload is None:
            return await client.get(self._endpoint(method), timeout=timeout)
        return await client.post(self._endpoint(method), json=payload, timeout=timeout)

    def _get_loop_client(self):
        loop = asyncio.get_running_loop()
        if self._cached_client is not None and not self._cached_client.is_closed and self._cached_loop is loop:
            return self._cached_client
        client = self._build_client(self._request_timeout)
        self._cached_client = client
        self._cached_loop = loop
        return client

    async def aclose(self):
        await _on_io_loop(self._close_cached())

    async def _close_cached(self):
        if self._cached_client is not None and not self._cached_client.is_closed:
            try:
                await self._cached_client.aclose()
            except Exception:
                pass
        self._cached_client = None
        self._cached_loop = None

    async def _call(self, method, *, payload=None, timeout=None):
        effective_timeout = timeout or self._request_timeout
        response = None
        for attempt in range(3):
            try:
                response = await _on_io_loop(
                    self._request(method, payload, effective_timeout)
                )
            except httpx.TimeoutException as exc:
                raise TelegramBotError(
                    f"Permintaan Telegram API ({method}) melewati batas waktu."
                ) from exc
            except httpx.HTTPError as exc:
                raise TelegramBotError(
                    f"Gagal terhubung ke Telegram API ({method})."
                ) from exc

            if response.status_code == 429 and attempt < 2:
                retry_after = 1.0
                try:
                    err_body = response.json()
                    params = err_body.get("parameters") if isinstance(err_body, dict) else None
                    if isinstance(params, dict) and params.get("retry_after") is not None:
                        retry_after = float(params["retry_after"])
                except (ValueError, TypeError):
                    retry_after = 1.0
                await asyncio.sleep(max(0.5, min(30.0, retry_after)))
                continue

            if response.status_code != 200:
                raise TelegramBotError(
                    f"Telegram API ({method}) mengembalikan HTTP {response.status_code}."
                )
            break

        try:
            data = response.json()
        except ValueError as exc:
            raise TelegramBotError(
                f"Respons Telegram API ({method}) bukan JSON yang valid."
            ) from exc

        if not isinstance(data, dict) or not data.get("ok"):
            description = (
                data.get("description")
                if isinstance(data, dict)
                else "kesalahan tidak diketahui"
            )
            raise TelegramBotError(
                f"Telegram API ({method}) menolak permintaan: {description}"
            )

        return data.get("result")

    async def get_me(self):
        result = await self._call("getMe", timeout=15.0)
        return result if isinstance(result, dict) else {}

    async def get_updates(self, *, offset=None, timeout=25):
        payload = {
            "timeout": int(timeout),
            "allowed_updates": ["message", "callback_query"],
        }
        if offset is not None:
            payload["offset"] = int(offset)

        result = await self._call(
            "getUpdates",
            payload=payload,
            timeout=float(timeout) + 10.0,
        )
        return result if isinstance(result, list) else []

    async def drain_backlog(self):
        """Lewati pesan yang menumpuk saat bot mati. Kembalikan offset berikutnya."""
        updates = await self.get_updates(offset=-1, timeout=0)
        ids = [u.get("update_id") for u in updates if isinstance(u, dict)]
        ids = [i for i in ids if isinstance(i, int)]
        return max(ids) + 1 if ids else None

    async def set_my_commands(self, commands):
        payload_commands = [
            {
                "command": str(cmd).lstrip("/").lower()[:32],
                "description": str(desc)[:256],
            }
            for cmd, desc in commands
            if str(cmd).strip() and str(desc).strip()
        ]
        if not payload_commands:
            return False
        result = await self._call(
            "setMyCommands",
            payload={"commands": payload_commands},
            timeout=15.0,
        )
        return bool(result)

    async def send_chat_action(self, chat_id, action="typing"):
        try:
            await self._call(
                "sendChatAction",
                payload={"chat_id": int(chat_id), "action": action},
                timeout=10.0,
            )
        except TelegramBotError:
            pass

    async def answer_callback_query(
        self, callback_query_id, *, text=None, show_alert=False
    ):
        payload = {"callback_query_id": str(callback_query_id)}
        if text:
            payload["text"] = str(text)[:200]
        if show_alert:
            payload["show_alert"] = True
        try:
            await self._call(
                "answerCallbackQuery",
                payload=payload,
                timeout=10.0,
            )
        except TelegramBotError:
            pass

    async def edit_message_text(
        self, chat_id, message_id, text, *, reply_markup=None, parse_mode="HTML"
    ):
        value = str(text or "").strip()
        if not value:
            return None
        if len(value) > 4000:
            value = value[:3997] + "..."

        if parse_mode == "HTML":
            payload = {
                "chat_id": int(chat_id),
                "message_id": int(message_id),
                "text": markdown_to_telegram_html(value),
                "parse_mode": "HTML",
            }
            if reply_markup is not None:
                payload["reply_markup"] = reply_markup
            try:
                return await self._call(
                    "editMessageText",
                    payload=payload,
                    timeout=15.0,
                )
            except TelegramBotError as exc:
                low = str(exc).lower()
                if "not modified" in low:
                    return None
                if "parse" not in low and "entit" not in low:
                    raise

        fallback_payload = {
            "chat_id": int(chat_id),
            "message_id": int(message_id),
            "text": value,
        }
        if reply_markup is not None:
            fallback_payload["reply_markup"] = reply_markup
        try:
            return await self._call(
                "editMessageText",
                payload=fallback_payload,
                timeout=15.0,
            )
        except TelegramBotError as exc:
            if "not modified" in str(exc).lower():
                return None
            raise

    async def delete_message(self, chat_id, message_id):
        """Delete a Telegram message (best-effort helper for transient prompts)."""
        return await self._call(
            "deleteMessage",
            payload={
                "chat_id": int(chat_id),
                "message_id": int(message_id),
            },
            timeout=15.0,
        )

    async def get_file(self, file_id):
        result = await self._call(
            "getFile",
            payload={"file_id": str(file_id)},
            timeout=15.0,
        )
        return result if isinstance(result, dict) else {}

    async def download_file(self, file_path, *, max_bytes=5 * 1024 * 1024):
        rel = str(file_path or "").strip().lstrip("/")
        if not rel or ".." in rel.split("/"):
            raise TelegramBotError("Path file Telegram tidak valid.")
        url = f"{self.BASE_URL}/file/bot{self._token}/{rel}"
        try:
            async with self._build_client(30.0) as client:
                async with client.stream("GET", url) as response:
                    if response.status_code != 200:
                        raise TelegramBotError(
                            f"Gagal mengunduh file Telegram (HTTP {response.status_code})."
                        )
                    buf = bytearray()
                    async for chunk in response.aiter_bytes():
                        buf.extend(chunk)
                        if len(buf) > max_bytes:
                            raise TelegramBotError(
                                "Ukuran file melebihi batas unduhan 5 MB."
                            )
                    return bytes(buf)
        except httpx.TimeoutException as exc:
            raise TelegramBotError(
                "Unduhan file Telegram melewati batas waktu."
            ) from exc
        except httpx.HTTPError as exc:
            raise TelegramBotError("Gagal mengunduh file dari Telegram.") from exc

    async def send_photo(self, chat_id, file_path, *, caption=None):
        from pathlib import Path as _Path

        path = _Path(file_path)
        if not path.is_file():
            raise TelegramBotError(f"Gambar tidak ditemukan: {path.name}")
        data = {"chat_id": str(int(chat_id))}
        if caption:
            data["caption"] = str(caption)[:1024]
        try:
            with path.open("rb") as fh:
                files = {"photo": (path.name, fh)}
                async with self._build_client(45.0) as client:
                    response = await client.post(
                        self._endpoint("sendPhoto"),
                        data=data,
                        files=files,
                    )
        except httpx.TimeoutException as exc:
            raise TelegramBotError(
                "Unggahan foto Telegram melewati batas waktu."
            ) from exc
        except httpx.HTTPError as exc:
            raise TelegramBotError(
                "Gagal mengirim foto ke Telegram."
            ) from exc

        if response.status_code != 200:
            raise TelegramBotError(
                f"Telegram API (sendPhoto) mengembalikan HTTP {response.status_code}."
            )
        payload = response.json()
        if not isinstance(payload, dict) or not payload.get("ok"):
            desc = (
                payload.get("description")
                if isinstance(payload, dict)
                else "kesalahan tidak diketahui"
            )
            raise TelegramBotError(
                f"Telegram API (sendPhoto) menolak permintaan: {desc}"
            )
        return payload.get("result")

    async def send_document(self, chat_id, file_path, *, caption=None):
        from pathlib import Path as _Path

        path = _Path(file_path)
        if not path.is_file():
            raise TelegramBotError(f"File tidak ditemukan: {path.name}")
        data = {"chat_id": str(int(chat_id))}
        if caption:
            data["caption"] = str(caption)[:1024]
        try:
            with path.open("rb") as fh:
                files = {"document": (path.name, fh)}
                async with self._build_client(45.0) as client:
                    response = await client.post(
                        self._endpoint("sendDocument"),
                        data=data,
                        files=files,
                    )
        except httpx.TimeoutException as exc:
            raise TelegramBotError(
                "Unggahan dokumen Telegram melewati batas waktu."
            ) from exc
        except httpx.HTTPError as exc:
            raise TelegramBotError(
                "Gagal mengirim dokumen ke Telegram."
            ) from exc

        if response.status_code != 200:
            raise TelegramBotError(
                f"Telegram API (sendDocument) mengembalikan HTTP {response.status_code}."
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise TelegramBotError(
                "Respons Telegram API (sendDocument) bukan JSON yang valid."
            ) from exc
        if not isinstance(payload, dict) or not payload.get("ok"):
            desc = (
                payload.get("description")
                if isinstance(payload, dict)
                else "kesalahan tidak diketahui"
            )
            raise TelegramBotError(
                f"Telegram API (sendDocument) menolak permintaan: {desc}"
            )
        return payload.get("result")

    async def edit_message_reply_markup(
        self, chat_id, message_id, *, reply_markup=None
    ):
        payload = {
            "chat_id": int(chat_id),
            "message_id": int(message_id),
            "reply_markup": (
                reply_markup
                if reply_markup is not None
                else {"inline_keyboard": []}
            ),
        }
        try:
            return await self._call(
                "editMessageReplyMarkup",
                payload=payload,
                timeout=10.0,
            )
        except TelegramBotError:
            return None

    async def send_message(
        self, chat_id, text, *, reply_markup=None, parse_mode="HTML"
    ):
        chunks = split_telegram_message(text)
        sent = []
        last_idx = len(chunks) - 1
        for idx, chunk in enumerate(chunks):
            markup = reply_markup if (reply_markup is not None and idx == last_idx) else None
            if parse_mode == "HTML":
                html_chunk = markdown_to_telegram_html(chunk)
                payload = {
                    "chat_id": int(chat_id),
                    "text": html_chunk,
                    "parse_mode": "HTML",
                }
                if markup is not None:
                    payload["reply_markup"] = markup
                try:
                    result = await self._call(
                        "sendMessage",
                        payload=payload,
                        timeout=20.0,
                    )
                    sent.append(result)
                    continue
                except TelegramBotError as exc:
                    if "parse" not in str(exc).lower() and "entit" not in str(exc).lower():
                        raise

            fallback_payload = {"chat_id": int(chat_id), "text": chunk}
            if markup is not None:
                fallback_payload["reply_markup"] = markup
            result = await self._call(
                "sendMessage",
                payload=fallback_payload,
                timeout=20.0,
            )
            sent.append(result)
        return sent


def build_main_menu_keyboard():
    """Return the main inline keyboard menu for Telegram."""
    return {
        "inline_keyboard": [
            [
                {"text": "📊 Status", "callback_data": "cmd:/status"},
                {"text": "🆕 Sesi Baru", "callback_data": "cmd:/new"},
            ],
            [
                {"text": "🤖 Provider", "callback_data": "cmd:/provider"},
                {"text": "🧠 Model", "callback_data": "cmd:/model"},
            ],
            [
                {"text": "💭 Memory", "callback_data": "cmd:/ingat_daftar"},
                {"text": "⚙️ Agent", "callback_data": "cmd:/agent"},
            ],
            [
                {"text": "📜 Riwayat", "callback_data": "cmd:/history_list"},
                {"text": "❓ Bantuan", "callback_data": "cmd:/help"},
            ],
        ]
    }


def build_back_menu_keyboard():
    """Return a single-button keyboard back to the main menu."""
    return {
        "inline_keyboard": [
            [{"text": "🏠 Menu Utama", "callback_data": "cmd:/start"}]
        ]
    }


def build_memory_list_keyboard(item_ids, *, limit=5):
    """Return manage inline buttons (restore/delete) for saved memory numbers."""
    rows = []
    for item_id in list(item_ids)[:limit]:
        sid = str(item_id).strip()
        if not sid:
            continue
        rows.append([
            {"text": f"↩ Pulihkan #{sid}", "callback_data": f"cmd:/ingat_pulihkan {sid}"[:64]},
            {"text": f"🗑 Hapus #{sid}", "callback_data": f"cmd:/ingat_hapus {sid}"[:64]},
        ])
    if not rows:
        return None
    rows.append([{"text": "🏠 Menu Utama", "callback_data": "cmd:/start"}])
    return {"inline_keyboard": rows}


def build_history_keyboard(item_ids, *, limit=5):
    """Return continue/view inline buttons for saved history sessions."""
    rows = []
    for item_id in list(item_ids)[:limit]:
        sid = str(item_id).strip()
        if not sid:
            continue
        rows.append([
            {"text": f"▶️ Lanjut #{sid}", "callback_data": f"cmd:/history_continue {sid}"[:64]},
            {"text": f"👁 Lihat #{sid}", "callback_data": f"cmd:/history_show {sid}"[:64]},
            {"text": f"🗑 #{sid}", "callback_data": f"cmd:/history_delete {sid}"[:64]},
        ])
    if not rows:
        return None
    rows.append([{"text": "🏠 Menu Utama", "callback_data": "cmd:/start"}])
    return {"inline_keyboard": rows}


def build_selection_keyboard(items, command_prefix, *, limit=8, columns=2):
    """Return a compact grid of inline selection buttons."""
    rows = []
    current = []
    for raw in list(items)[:limit]:
        value = str(raw).strip()
        if not value:
            continue
        callback = f"cmd:{command_prefix} {value}"
        if len(callback.encode("utf-8")) > 64:
            continue
        label = value if len(value) <= 20 else value[:19] + "…"
        current.append({"text": label, "callback_data": callback})
        if len(current) >= columns:
            rows.append(current)
            current = []
    if current:
        rows.append(current)
    if not rows:
        return None
    rows.append([{"text": "🏠 Menu Utama", "callback_data": "cmd:/start"}])
    return {"inline_keyboard": rows}


def build_tool_confirm_keyboard(confirm_id, choices=None):
    """Build inline confirmation keyboard (2 or 4 buttons) for agent tools."""
    cid = str(confirm_id or "").strip()
    if choices and len(choices) == 4:
        return {
            "inline_keyboard": [
                [
                    {"text": "✅ Ya sekali", "callback_data": f"confirm:{cid}:once"},
                    {"text": "🕒 Sesi ini", "callback_data": f"confirm:{cid}:sess"},
                ],
                [
                    {"text": "⭐ Selalu", "callback_data": f"confirm:{cid}:prov"},
                    {"text": "❌ Tidak", "callback_data": f"confirm:{cid}:deny"},
                ],
            ]
        }
    allow_tok = "once" if choices is not None else "allow"
    allow_lbl = "✅ Ya sekali" if choices is not None else "✅ Izinkan"
    deny_lbl = "❌ Tidak" if choices is not None else "❌ Tolak"
    return {
        "inline_keyboard": [
            [
                {"text": allow_lbl, "callback_data": f"confirm:{cid}:{allow_tok}"},
                {"text": deny_lbl, "callback_data": f"confirm:{cid}:deny"},
            ]
        ]
    }


def build_undo_keyboard(undo_id):
    """Build single-button inline keyboard to undo the last reversible storage change."""
    uid = str(undo_id or "").strip()
    callback = f"undo:{uid}"[:64]
    return {
        "inline_keyboard": [
            [{"text": "↩ Batalkan perubahan terakhir", "callback_data": callback}]
        ]
    }


def build_storage_list_keyboard(folders, *, current_path="", is_all=False, columns=2):
    """Build inline folder navigation keyboard for /storage list."""
    rows = []
    current = []
    for raw in list(folders or []):
        folder = str(raw).strip().strip("/")
        if not folder:
            continue
        callback = f"cmd:/storage list {folder}"
        if len(callback.encode("utf-8")) > 64:
            continue
        short = folder.rsplit("/", 1)[-1]
        label = f"📁 {short}" if len(short) <= 18 else f"📁 {short[:17]}…"
        current.append({"text": label, "callback_data": callback})
        if len(current) >= columns:
            rows.append(current)
            current = []
    if current:
        rows.append(current)

    nav_row = []
    cur_clean = str(current_path or "").strip().strip("/")
    if cur_clean and not is_all:
        parent = cur_clean.rsplit("/", 1)[0] if "/" in cur_clean else ""
        back_cmd = f"cmd:/storage list {parent}" if parent else "cmd:/storage list"
        if len(back_cmd.encode("utf-8")) > 64:
            back_cmd = "cmd:/storage list"
        nav_row.append({"text": "⬆ Kembali", "callback_data": back_cmd})
    if not is_all:
        nav_row.append({"text": "📋 Semua File", "callback_data": "cmd:/storage list all"})
    else:
        nav_row.append({"text": "📁 Ringkas", "callback_data": "cmd:/storage list"})
    if nav_row:
        rows.append(nav_row)
    rows.append([{"text": "🏠 Menu Utama", "callback_data": "cmd:/start"}])
    return {"inline_keyboard": rows}
