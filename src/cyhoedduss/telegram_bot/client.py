"""Minimal secure Telegram Bot API client using httpx."""

import re

import httpx

from ..errors import CyhoeddussError
from ..providers.transport import create_secure_ssl_context
from .conversation_ui import split_telegram_message


_TOKEN_PATTERN = re.compile(r"^\d{5,20}:[A-Za-z0-9_-]{20,128}$")

DEFAULT_TELEGRAM_COMMANDS = (
    ("start", "Mulai & cek status bot CYHOEDDUSS-MNEMOS"),
    ("status", "Status koneksi, provider & model aktif"),
    ("new", "Mulai sesi percakapan baru"),
    ("history_list", "Daftar sesi tersimpan"),
    ("history_continue", "Lanjutkan sesi (/history_continue <no>)"),
    ("ingat", "Simpan ingatan baru (/ingat <teks>)"),
    ("ingat_daftar", "Lihat kandidat ingatan tertunda"),
    ("ingat_setujui", "Setujui kandidat (/ingat_setujui <id>)"),
    ("ingat_tolak", "Tolak kandidat (/ingat_tolak <id>)"),
    ("compact", "Ringkas konteks percakapan"),
    ("help", "Tampilkan semua daftar perintah"),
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
    "/ingat_daftar": "/ingat daftar",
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
    "/ingat_ekstrak": "/ingat ekstrak",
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
    "/schedule": "/schedule list",
    "/schedule_list": "/schedule list",
    "/schedule_tick": "/schedule tick",
    "/storage": "/storage list",
    "/storage_list": "/storage list",
    "/storage_info": "/storage info",
    "/storage_access_on": "/storage access on",
    "/storage_access_off": "/storage access off",
    "/storage_access_status": "/storage access status",
}

_ARG_COMMAND_MAP = {
    "/provider_select": ("/provider select", "Contoh: /provider_select gemini"),
    "/model_select": ("/model select", "Contoh: /model_select gpt-5"),
    "/ingat_setujui": ("/ingat setujui", "Contoh: /ingat_setujui 1"),
    "/ingat_tolak": ("/ingat tolak", "Contoh: /ingat_tolak 1"),
    "/persona_address": ("/persona address", None),
    "/history_show": ("/history show", "Contoh: /history_show 1"),
    "/history_continue": ("/history continue", "Contoh: /history continue 1"),
    "/history_delete": ("/history delete", "Contoh: /history_delete 1"),
    "/history_rename": ("/history rename", "Contoh: /history rename 1 Judul Baru"),
    "/history_search": ("/history search", "Contoh: /history search kata kunci"),
    "/ingat_patch": ("/ingat patch", "Contoh: /ingat_patch 1 isi baru"),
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

    if lowered_head in _EXACT_COMMAND_MAP:
        mapped = _EXACT_COMMAND_MAP[lowered_head]
        return (f"{mapped} {rest}" if rest else mapped), None

    return (f"{head} {rest}" if rest else head), None


class TelegramBotError(CyhoeddussError):
    """Raised when Telegram Bot API communication or validation fails."""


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

    def _endpoint(self, method):
        return f"{self.BASE_URL}/bot{self._token}/{method}"

    def _build_client(self, timeout):
        kwargs = {
            "timeout": timeout,
            "follow_redirects": False,
            "trust_env": False,
        }
        if self._transport is not None:
            kwargs["transport"] = self._transport
        else:
            kwargs["verify"] = create_secure_ssl_context()
        return httpx.AsyncClient(**kwargs)

    async def _call(self, method, *, payload=None, timeout=None):
        effective_timeout = timeout or self._request_timeout
        try:
            async with self._build_client(effective_timeout) as client:
                if payload is None:
                    response = await client.get(self._endpoint(method))
                else:
                    response = await client.post(
                        self._endpoint(method),
                        json=payload,
                    )
        except httpx.TimeoutException as exc:
            raise TelegramBotError(
                f"Permintaan Telegram API ({method}) melewati batas waktu."
            ) from exc
        except httpx.HTTPError as exc:
            raise TelegramBotError(
                f"Gagal terhubung ke Telegram API ({method})."
            ) from exc

        if response.status_code != 200:
            raise TelegramBotError(
                f"Telegram API ({method}) mengembalikan HTTP {response.status_code}."
            )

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
            "allowed_updates": ["message"],
        }
        if offset is not None:
            payload["offset"] = int(offset)

        result = await self._call(
            "getUpdates",
            payload=payload,
            timeout=float(timeout) + 10.0,
        )
        return result if isinstance(result, list) else []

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

    async def send_message(self, chat_id, text):
        chunks = split_telegram_message(text)
        sent = []
        for chunk in chunks:
            result = await self._call(
                "sendMessage",
                payload={"chat_id": int(chat_id), "text": chunk},
                timeout=20.0,
            )
            sent.append(result)
        return sent
