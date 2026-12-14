"""Minimal secure Telegram Bot API client using httpx."""

import re

import httpx

from ..errors import CyhoeddussError
from ..providers.transport import create_secure_ssl_context
from .conversation_ui import split_telegram_message


_TOKEN_PATTERN = re.compile(r"^\d{5,20}:[A-Za-z0-9_-]{20,128}$")

DEFAULT_TELEGRAM_COMMANDS = (
    ("start", "Mulai & cek status bot CYHOEDDUSS"),
    ("help", "Tampilkan semua daftar perintah"),
    ("status", "Periksa status koneksi, provider & Vault"),
    ("provider_list", "Daftar semua provider tersedia"),
    ("provider_select", "Pilih provider (/provider_select <nama>)"),
    ("provider_memory_status", "Cek izin Recall Smart Memory provider"),
    ("provider_memory_on", "Aktifkan izin Recall Smart Memory"),
    ("provider_memory_off", "Nonaktifkan izin Recall Smart Memory"),
    ("provider_auth_anonymous", "Gunakan AI Horde mode anonim"),
    ("provider_auth_api_key", "Gunakan AI Horde dengan API key Vault"),
    ("model_list", "Daftar model provider aktif"),
    ("model_refresh", "Perbarui status model provider aktif"),
    ("model_select", "Pilih model (/model_select <nama>)"),
    ("search", "Aktifkan Web Search untuk 1 pesan berikutnya"),
    ("search_status", "Cek status aktivasi Web Search"),
    ("search_off", "Batalkan aktivasi Web Search"),
    ("ingat", "Simpan ingatan baru (/ingat <teks>)"),
    ("ingat_daftar", "Lihat kandidat ingatan tertunda"),
    ("ingat_setujui", "Setujui kandidat (/ingat_setujui <id>)"),
    ("ingat_tolak", "Tolak kandidat (/ingat_tolak <id>)"),
    ("persona_address", "Lihat/atur panggilan (/persona_address <nama>)"),
    ("persona_address_reset", "Reset nama panggilan Persona"),
    ("history_list", "Daftar riwayat sesi lokal"),
    ("history_show", "Lihat isi sesi (/history_show <id>)"),
    ("history_continue", "Lanjutkan sesi (/history_continue <id>)"),
    ("history_delete", "Hapus sesi (/history_delete <id>)"),
    ("vault_status", "Cek status Credential Vault"),
    ("vault_list", "Daftar provider yang tersimpan di Vault"),
    ("ds_search_on", "Aktifkan DeepSeek Search"),
    ("ds_search_off", "Nonaktifkan DeepSeek Search"),
    ("ds_thinking_on", "Aktifkan DeepSeek Thinking"),
    ("ds_thinking_off", "Nonaktifkan DeepSeek Thinking"),
    ("ds_status", "Cek pengaturan DeepSeek"),
    ("new", "Mulai sesi percakapan baru"),
    ("history_rename", "Ubah judul sesi (/history_rename <no> <judul>)"),
    ("history_search", "Cari pesan lintas sesi (/history_search <teks>)"),
    ("project", "Lihat status proyek aktif"),
    ("project_list", "Daftar semua proyek"),
    ("project_create", "Buat proyek (/project_create <nama|tujuan>)"),
    ("project_select", "Pilih proyek aktif (/project_select <no>)"),
    ("project_decide", "Catat keputusan proyek (/project_decide <teks>)"),
    ("project_task", "Tambah tugas proyek (/project_task <teks>)"),
    ("project_done", "Selesaikan tugas proyek (/project_done <no>)"),
    ("project_ask", "Catat pertanyaan proyek (/project_ask <teks>)"),
    ("project_resolve", "Selesaikan pertanyaan (/project_resolve <no>)"),
    ("project_clear", "Lepas proyek aktif"),
    ("project_delete", "Hapus proyek (/project_delete <no>)"),
    ("ingat_patch", "Perbarui memori (/ingat_patch <no> <teks>)"),
    ("ingat_ekstrak", "Ekstrak kandidat memori via AI"),
    ("persona_list", "Daftar persona tersimpan"),
    ("persona_select", "Pilih persona aktif (/persona_select <no>)"),
    ("persona_delete", "Hapus persona (/persona_delete <no>)"),
    ("agent_on", "Aktifkan mode Agent Tool Loop"),
    ("agent_off", "Matikan mode Agent Tool Loop"),
    ("agent_status", "Cek status mode Agent"),
    ("skill_list", "Daftar skill tersimpan"),
    ("skill_show", "Lihat isi skill (/skill_show <no>)"),
    ("skill_use", "Aktifkan skill (/skill_use <no>)"),
    ("skill_clear", "Lepas skill aktif"),
    ("skill_create", "Buat skill (/skill_create <nama|desk|isi>)"),
    ("skill_pending", "Lihat usulan skill tertunda"),
    ("skill_approve", "Setujui usulan skill (/skill_approve <no>)"),
    ("skill_reject", "Tolak usulan skill (/skill_reject <no>)"),
    ("skill_delete", "Hapus skill (/skill_delete <no>)"),
    ("compact", "Statistik kompresi konteks"),
    ("schedule_list", "Daftar tugas terjadwal"),
    ("schedule_add", "Buat jadwal (/schedule_add <nama|jadwal|prompt>)"),
    ("schedule_run", "Jalankan jadwal sekarang (/schedule_run <no>)"),
    ("schedule_tick", "Jalankan semua jadwal jatuh tempo"),
    ("schedule_pause", "Jeda tugas terjadwal (/schedule_pause <no>)"),
    ("schedule_resume", "Aktifkan kembali jadwal (/schedule_resume <no>)"),
    ("schedule_delete", "Hapus tugas terjadwal (/schedule_delete <no>)"),
    ("storage_list", "Daftar file di folder kerja storage"),
    ("storage_info", "Cek status folder kerja storage"),
    ("storage_access_on", "Izinkan Agent baca storage"),
    ("storage_access_off", "Cabut izin Agent baca storage"),
    ("storage_access_status", "Cek status izin storage Agent"),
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
