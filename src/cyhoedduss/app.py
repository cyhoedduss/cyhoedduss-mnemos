"""Native Termux testing shell for CYHOEDDUSS NEXUS."""

import asyncio
import getpass
import re
import shutil
import sys
import textwrap
import subprocess
import time
from collections.abc import Mapping

from .commands import CommandProcessor
from .config import ConfigManager
from .core import CoreEngine
from .errors import CyhoeddussError, ProviderError, ValidationError
from .models import ProviderRequest
from .persona.manager import PersonaManager
from .history.manager import HistoryManager, SessionManager
from .history.encryption import HistoryCipher
from .storage.database import SQLiteDatabase
from .providers.gemini import GeminiProviderAdapter
from .providers.groq import GroqProviderAdapter
from .vault_session import VaultSessionManager


MINT = "\033[38;2;112;221;181m"
CYAN = "\033[38;2;85;199;232m"
RESET = "\033[0m"


class NexusApplication:
    """Small provider-testing shell; not the final NEXUS interface."""

    VERIFIED_GEMINI_MODELS = (
        "gemini-3.1-flash-lite",
        "gemini-3-flash-preview",
        "gemini-3.5-flash-lite",
    )
    VERIFIED_GROQ_MODELS = (
        "openai/gpt-oss-20b",
        "openai/gpt-oss-120b",
        "qwen/qwen3.8-27b",
    )

    @classmethod
    def _verified_models_for(cls, provider_id):
        return {
            "gemini": cls.VERIFIED_GEMINI_MODELS,
            "groq": cls.VERIFIED_GROQ_MODELS,
        }.get(provider_id)

    def __init__(
        self,
        *,
        input_fn=input,
        secret_fn=getpass.getpass,
        output=None,
        engine=None,
        config=None,
        vault=None,
        color=None,
        database=None,
    ):
        self.input_fn = input_fn
        self.secret_fn = secret_fn
        self.output = output or (lambda value="": print(value))
        self.config = config or ConfigManager()
        self.config.load()
        self.vault = vault or VaultSessionManager()
        if engine is None:
            database = database or SQLiteDatabase()
            self.engine = CoreEngine(
                persona_manager=PersonaManager(database=database),
                vault_session_manager=self.vault,
            )
        else:
            self.engine = engine

        self.database = database
        self.history_cipher = (
            HistoryCipher(database, self.vault)
            if database is not None else None
        )
        self.history_status = (
            self.history_cipher.prepare()
            if self.history_cipher is not None else None
        )
        self.session_manager = (
            SessionManager(database, self.vault, self.history_cipher)
            if database is not None else None
        )
        self.history_manager = (
            HistoryManager(database, self.vault, self.history_cipher)
            if database is not None else None
        )
        self._active_conversation_id = None
        self._active_conversation_provider = None
        self.commands = CommandProcessor()
        self.selected_provider = None
        self.selected_model = self.config.get("default_model")
        self.running = True
        self.connection_status = "OFFLINE"
        self.connection_detail = "Belum terhubung"
        self.connected_provider = None
        self.connected_model = None
        self.color = (
            sys.stdout.isatty() if color is None else bool(color)
        )
        self.interactive_terminal = output is None and sys.stdout.isatty()
        self._header_rendered = False
        self._register_available_providers()

        configured = self.config.get("default_provider")
        if configured and configured in self.engine.list_providers():
            self.selected_provider = configured

    def _register_available_providers(self):
        if "gemini" not in self.engine.list_providers():
            self.engine.register_provider(GeminiProviderAdapter())
        if "groq" not in self.engine.list_providers():
            self.engine.register_provider(GroqProviderAdapter())

        # Aktifkan System Persona hanya untuk provider aktif NEXUS.
        for provider_id in ("gemini", "groq"):
            self.engine.permission_manager.set_permission(
                provider_id, "persona", True
            )

    def _paint(self, value, color):
        if not self.color:
            return value
        return f"{color}{value}{RESET}"

    def _wrap_response(self, value):
        terminal_width = shutil.get_terminal_size(
            fallback=(64, 24)
        ).columns
        width = max(20, min(terminal_width, 64) - 2)
        wrapped_lines = []

        for line in value.splitlines():
            if not line.strip():
                wrapped_lines.append("")
                continue

            leading = line[:len(line) - len(line.lstrip())]
            content = line[len(leading):]
            bullet = re.match(r"(?:[-*+]\s+|\d+[.)]\s+)", content)
            continuation = leading
            if bullet:
                continuation += " " * len(bullet.group(0))

            wrapped_lines.append(textwrap.fill(
                content,
                width=max(20, width - len(leading)),
                initial_indent=leading,
                subsequent_indent=continuation,
                break_long_words=False,
                break_on_hyphens=False,
            ))

        return "\n".join(wrapped_lines)

    def _divider(self):
        width = shutil.get_terminal_size(fallback=(64, 24)).columns
        width = max(1, min(width, 64))
        self.output(self._paint("─" * width, CYAN))

    def _connection_label(self):
        labels = {
            "ONLINE": "● ONLINE",
            "CHECKING": "◌ CHECKING",
            "OFFLINE": "● OFFLINE",
        }
        return labels.get(self.connection_status, "● OFFLINE")

    def _render_connection_status(self):
        ui = getattr(self, "_conversation_ui", None)
        if ui is not None:
            ui.set_status(self.connection_status)
            return

        if getattr(self, "_conversation_active", False):
            if self.interactive_terminal and self._header_rendered:
                width = max(
                    20,
                    min(
                        shutil.get_terminal_size(
                            fallback=(64, 24)
                        ).columns,
                        64,
                    ),
                )
                title = "CYHOEDDUSS NEXUS"
                label = self._connection_label()
                label_color = (
                    MINT if self.connection_status == "ONLINE"
                    else CYAN if self.connection_status == "CHECKING"
                    else "\033[38;2;220;110;110m"
                )
                spaces = max(1, width - len(title) - len(label))
                header = (
                    self._paint("\033[1m" + title + "\033[0m", MINT)
                    + " " * spaces
                    + self._paint(label, label_color)
                )
                sys.stdout.write("\033[s")
                sys.stdout.write(f"\033[2;1H\033[2K{header}")
                sys.stdout.write("\033[u")
                sys.stdout.flush()
            return

        width = max(
            20,
            min(shutil.get_terminal_size(fallback=(64, 24)).columns, 64),
        )
        vault_state = getattr(self.vault, "state", None)
        vault_unlocked = getattr(self.vault, "is_unlocked", False)
        vault_value = getattr(
            vault_state,
            "value",
            "UNLOCKED" if vault_unlocked else "LOCKED",
        )
        vault_label = (
            f"Vault: {'TERBUKA' if vault_value == 'UNLOCKED' else 'TERKUNCI'}"
        )

        if self.connection_status == "ONLINE":
            status_lines = [
                f"Provider: {self.connected_provider}",
                f"Model: {self.connected_model}",
                vault_label,
            ]
            color = MINT
        else:
            detail = self.connection_detail or ""
            detail_lines = textwrap.wrap(
                detail,
                width=width,
                break_long_words=False,
                break_on_hyphens=False,
            )[:2]
            status_lines = [
                *(detail_lines + [""] * (2 - len(detail_lines))),
                vault_label,
            ]
            color = (
                CYAN if self.connection_status == "CHECKING"
                else "\033[38;2;220;110;110m"
            )

        if self.interactive_terminal and self._header_rendered:
            label = self._connection_label()
            label_color = (
                MINT if self.connection_status == "ONLINE"
                else CYAN if self.connection_status == "CHECKING"
                else "\033[38;2;220;110;110m"
            )
            title = "CYHOEDDUSS NEXUS"
            spaces = max(1, width - len(title) - len(label))
            header = (
                self._paint("\033[1m" + title + "\033[0m", MINT)
                + " " * spaces
                + self._paint(label, label_color)
            )
            sys.stdout.write("\033[s")
            sys.stdout.write(f"\033[2;1H\033[2K{header}")
            for row, line in enumerate(status_lines, start=3):
                sys.stdout.write(f"\033[{row};1H\033[2K")
                sys.stdout.write(self._paint(line, color))
            sys.stdout.write("\033[u")
            sys.stdout.flush()
        else:
            for line in status_lines:
                self.output(self._paint(line, color))

    def render_header(self):
        self._header_rendered = False
        self._divider()
        width = max(
            20,
            min(shutil.get_terminal_size(fallback=(64, 24)).columns, 64),
        )
        title = "CYHOEDDUSS NEXUS"
        label = self._connection_label()
        label_color = (
            MINT if self.connection_status == "ONLINE"
            else CYAN if self.connection_status == "CHECKING"
            else "\033[38;2;220;110;110m"
        )
        spaces = max(1, width - len(title) - len(label))
        header = (
            self._paint("\033[1m" + title + "\033[0m", MINT)
            + " " * spaces
            + self._paint(label, label_color)
        )
        self.output(header)
        self.output("")
        self.output(self._paint(
            "Intelligent & Secure AI Provider Gateway", CYAN
        ))
        self._divider()
        self.output("Gunakan /help untuk perintah operasional.")
        self._header_rendered = self.interactive_terminal

    def _clear_screen(self):
        self._header_rendered = False
        if sys.stdout.isatty():
            subprocess.run(["clear"], check=False)
        else:
            sys.stdout.write("\033[2J\033[H")
            sys.stdout.flush()

    def _show_main_menu(self):
        self.output("")
        self.output("Selamat datang!")
        self.output("")
        self.output(f"Provider : {self.selected_provider or 'Belum dipilih'}")
        self.output(f"Model    : {self.selected_model or 'Belum dipilih'}")
        self.output(f"Koneksi  : {self._connection_label()}")
        menu_vault_state = getattr(self.vault, "state", None)
        menu_vault_unlocked = getattr(self.vault, "is_unlocked", False)
        menu_vault_value = getattr(
            menu_vault_state,
            "value",
            "UNLOCKED" if menu_vault_unlocked else "LOCKED",
        )
        menu_vault_label = "TERBUKA" if menu_vault_value == "UNLOCKED" else "TERKUNCI"
        self.output(f"Vault    : {menu_vault_label}")
        self.output("")
        self.output("1. Mulai percakapan")
        self.output("2. Vault")
        self.output("3. Provider")
        self.output("4. Status sistem")
        self.output("5. Bantuan")
        self.output("0. Keluar")

    def _menu_provider(self):
        providers = self.engine.list_providers()
        self.output("Pilih provider:")
        for index, provider in enumerate(providers, 1):
            self.output(f"{index}. {provider}")
        self.output("0. Kembali")
        choice = self.input_fn("Provider > ").strip()
        if choice == "0":
            return
        if not choice.isdigit() or not 1 <= int(choice) <= len(providers):
            raise ValidationError("Nomor provider tidak valid.")
        self._select_provider(providers[int(choice) - 1])
        self._menu_model()

    def _menu_model(self):
        if not self.selected_provider:
            raise ValidationError("Pilih provider terlebih dahulu.")

        if self.selected_provider in ("gemini", "groq"):
            if self.selected_provider == "gemini":
                models = self.VERIFIED_GEMINI_MODELS
                provider_label = "Gemini"
            else:
                models = self.VERIFIED_GROQ_MODELS
                provider_label = "Groq"
            self.output(f"Model {provider_label} terverifikasi:")
            for index, model in enumerate(models, 1):
                self.output(f"{index}. {model}")
            self.output("0. Kembali")
            choice = self.input_fn("Model > ").strip()
            if choice == "0":
                return
            if choice.isdigit() and 1 <= int(choice) <= len(models):
                choice = models[int(choice) - 1]
            self._select_model(choice)
            return

        self.output(
            "Masukkan ID model yang didukung provider. "
            "Katalog model belum diverifikasi oleh NEXUS."
        )
        model = self.input_fn("ID model (0 untuk kembali) > ").strip()
        if model and model != "0":
            self._select_model(model)

    def _menu_vault(self):
        while self.running:
            self.output("")
            self.output("Pengelolaan Credential Vault")
            self.output("1. Status Vault")
            self.output("2. Buat Vault")
            self.output("3. Buka Vault")
            self.output("4. Kunci Vault")
            self.output("5. Simpan API key")
            self.output("6. Hapus API key")
            self.output("7. Daftar credential")
            self.output("0. Kembali")

            try:
                choice = self.input_fn("Vault > ").strip()
            except (EOFError, KeyboardInterrupt, StopIteration):
                self.output("")
                return

            if choice == "0":
                return

            actions = {
                "1": ("status",),
                "2": ("init",),
                "3": ("unlock",),
                "4": ("lock",),
                "7": ("list",),
            }

            try:
                if choice in actions:
                    self._vault_command(*actions[choice])
                elif choice in ("5", "6"):
                    providers = self.engine.list_providers()
                    self.output("Pilih provider:")
                    for index, provider in enumerate(providers, 1):
                        self.output(f"{index}. {provider}")

                    try:
                        selected = self.input_fn("Provider > ").strip()
                    except (EOFError, KeyboardInterrupt, StopIteration):
                        self.output("")
                        return

                    if selected.isdigit() and 1 <= int(selected) <= len(providers):
                        selected = providers[int(selected) - 1]

                    if choice == "5":
                        self._vault_command("add", selected)
                    else:
                        self._vault_command("remove", selected)
                else:
                    self.output("Pilihan tidak dikenal. Masukkan angka 0 sampai 7.")
            except (CyhoeddussError, ValueError) as exc:
                self.output(f"Error: {exc}")

    def _conversation(self):
        if not self.selected_provider:
            raise ValidationError("Pilih provider terlebih dahulu.")
        if not self.selected_model:
            raise ValidationError("Pilih model terlebih dahulu.")

        if self.interactive_terminal and self.input_fn is input:
            from .terminal_ui import CursesConversationUI

            ui = CursesConversationUI(status=self.connection_status)
            previous_output = self.output
            self._conversation_ui = ui
            self.output = ui.write
            self._conversation_active = True
            self._header_rendered = True
            ui.write("Percakapan dimulai. Ketik /back untuk kembali ke menu.")

            def on_line(line):
                try:
                    self.handle_line(line)
                except (CyhoeddussError, ValueError) as exc:
                    self.output(f"Error: {exc}")

            try:
                ui.run(
                    on_line,
                    should_continue=lambda: self.running,
                )
            finally:
                self.output = previous_output
                self._conversation_ui = None
                self._conversation_active = False
            return

        self._clear_screen()
        self.render_header()
        self.output("Percakapan dimulai. Ketik /back untuk kembali ke menu.")
        self._conversation_active = True
        try:
            while self.running:
                try:
                    line = self.input_fn(self._paint("Kamu > ", MINT))
                except (EOFError, KeyboardInterrupt):
                    self.output("")
                    self.running = False
                    return
                if line.strip().lower() in ("/back", "/menu"):
                    return
                try:
                    self.handle_line(line)
                except (CyhoeddussError, ValueError) as exc:
                    self.output(f"Error: {exc}")
        finally:
            self._conversation_active = False

    def _help_menu(self):
        self._help()
        while self.running:
            try:
                line = self.input_fn("Bantuan > ").strip()
            except (EOFError, KeyboardInterrupt, StopIteration):
                self.output("")
                return

            if line.lower() in ("/back", "/menu"):
                return
            if not line:
                continue

            try:
                self.handle_line(line)
            except (CyhoeddussError, ValueError) as exc:
                self.output(f"Error: {exc}")

    def _help(self):
        self.output("Perintah NEXUS Testing:")
        self.output("  /help                 Tampilkan bantuan")
        self.output("  /status               Periksa status aktual")
        self.output("  /provider list        Daftar provider tersedia")
        self.output("  /provider select ID   Pilih provider")
        self.output("  /model list           Daftar model provider terverifikasi")
        self.output("  /model select NAMA    Pilih model")
        self.output("  /history list         Daftar sesi lokal")
        self.output("  /history show ID      Lihat isi sesi")
        self.output("  /history continue ID  Lanjutkan sesi")
        self.output("  /history delete ID    Hapus sesi")
        self.output("  /vault status         Status Vault")
        self.output("  /vault init           Buat Vault baru")
        self.output("  /vault unlock         Buka Vault")
        self.output("  /vault lock           Kunci Vault")
        self.output("  /vault add ID         Simpan API key")
        self.output("  /vault remove ID      Hapus API key")
        self.output("  /vault list           Daftar provider berkredensial")
        self.output("  /exit                 Keluar")

    def _status(self):
        providers = self.engine.list_providers()
        self.output("Status NEXUS:")
        self.output(f"  Koneksi            : {self._connection_label()}")
        self.output(f"  Detail koneksi     : {self.connection_detail}")
        if self.connection_status == "ONLINE":
            self.output(f"  Provider aktif     : {self.connected_provider}")
            self.output(f"  Model aktif        : {self.connected_model}")
        self.output(f"  Provider terdaftar : {', '.join(providers) or 'Tidak ada'}")
        self.output(
            f"  Provider dipilih   : {self.selected_provider or 'Belum dipilih'}"
        )
        self.output(
            f"  Model dipilih      : {self.selected_model or 'Belum dipilih'}"
        )
        if self.selected_provider:
            adapter = self.engine.provider_registry.get(
                self.selected_provider
            )
            needs_key = getattr(adapter, "requires_credentials", False)
            self.output(
                "  Autentikasi        : "
                + ("Diperlukan" if needs_key else "Tidak diperlukan")
            )
            if needs_key and self.vault.is_unlocked:
                present = bool(self.vault.get(self.selected_provider))
                self.output(
                    "  Kredensial         : "
                    + ("Tersedia" if present else "Belum tersedia")
                )

    def _select_provider(self, provider_id):
        provider_id = provider_id.strip().lower()
        self.engine.provider_registry.get(provider_id)
        if provider_id != self.selected_provider:
            self._active_conversation_id = None
            self._active_conversation_provider = None
            self.selected_model = None
            self.config.update(default_model=None)
        self.selected_provider = provider_id
        self.connection_status = "OFFLINE"
        self.connection_detail = "Provider berubah; koneksi belum diuji"
        self.connected_provider = None
        self.connected_model = None
        self.config.update(default_provider=provider_id)
        self.output(f"Provider dipilih: {provider_id}")

    def _select_model(self, model):
        if not model or len(model) > ProviderRequest.MAX_MODEL_LENGTH:
            raise ValidationError("Nama model tidak valid.")
        verified_models = self._verified_models_for(self.selected_provider)
        if verified_models is not None and model not in verified_models:
            raise ValidationError(
                f"Model {self.selected_provider} belum diverifikasi dan "
                "tidak dapat dipilih. Gunakan /model list untuk melihat "
                "pilihan resmi NEXUS."
            )
        self.selected_model = model
        self.connection_status = "OFFLINE"
        self.connection_detail = "Model berubah; koneksi belum diuji"
        self.connected_provider = None
        self.connected_model = None
        self.config.update(default_model=model)
        self.output(f"Model dipilih: {model}")

    def _list_gemini_models(self):
        if not self.selected_provider:
            raise ValidationError("Pilih provider terlebih dahulu.")

        models = self._verified_models_for(self.selected_provider)
        if models is None:
            raise ValidationError(
                "Katalog model provider ini belum diverifikasi."
            )

        self.output(
            f"Model {self.selected_provider.upper()} terverifikasi:"
        )
        for model_id in models:
            self.output(f"  {model_id}")
        self.output("Pilih dengan: /model select NAMA_MODEL")

    def _secret_input(self, prompt):
        ui = getattr(self, "_conversation_ui", None)
        if ui is not None:
            return ui.suspend_call(self.secret_fn, prompt)
        return self.secret_fn(prompt)

    def _vault_command(self, action, provider_id=None):
        if action == "status":
            self.output(f"Vault: {self.vault.state.value}")
            return

        if action == "init":
            if self.vault.path.exists():
                raise ValidationError(
                    "Vault sudah ada. Gunakan /vault unlock."
                )
            first = self._secret_input("Buat passphrase Vault: ")
            second = self._secret_input("Ulangi passphrase: ")
            self.vault.initialize(first, second)
            self.output("Vault berhasil dibuat dan dibuka.")
            if self.interactive_terminal and self._header_rendered:
                self._render_connection_status()
            return

        if action == "unlock":
            if self.vault.is_unlocked:
                self.output("Vault sudah terbuka.")
                return
            phrase = self._secret_input("Passphrase Vault: ")
            self.vault.unlock(phrase)
            self.output("Vault berhasil dibuka.")
            if self.interactive_terminal and self._header_rendered:
                self._render_connection_status()
            return

        if action == "lock":
            self.vault.lock()
            self.output("Vault dikunci.")
            if self.interactive_terminal and self._header_rendered:
                self._render_connection_status()
            return

        if action == "list":
            providers = (
                self.vault.list_providers()
                if self.vault.is_unlocked else None
            )
            if providers is None:
                raise ValidationError("Buka Vault terlebih dahulu.")
            self.output(
                "Provider berkredensial: "
                + (", ".join(providers) if providers else "Kosong")
            )
            return

        if action == "add":
            self.engine.provider_registry.get(provider_id)
            if not self.vault.is_unlocked:
                phrase = self._secret_input("Passphrase Vault: ")
                self.vault.unlock(phrase)
            phrase = self._secret_input(
                "Verifikasi passphrase Vault: "
            )
            self.vault.verify_passphrase(phrase)
            credential = self._secret_input(
                f"API key untuk {provider_id}: "
            )
            self.vault.set(provider_id, credential)
            del credential
            self.output(f"Kredensial {provider_id} tersimpan.")
            return

        if action == "remove":
            self.engine.provider_registry.get(provider_id)
            phrase = self._secret_input(
                "Verifikasi passphrase Vault: "
            )
            self.vault.verify_passphrase(phrase)
            removed = self.vault.delete(provider_id)
            self.output(
                "Kredensial dihapus."
                if removed else "Kredensial tidak ditemukan."
            )
            return

        raise ValidationError("Operasi Vault tidak dikenal.")

    def _chat(self, message):
        if not self.selected_provider:
            raise ValidationError(
                "Pilih provider terlebih dahulu: /provider select gemini"
            )
        if not self.selected_model:
            raise ValidationError(
                "Pilih model terlebih dahulu: /model select NAMA_MODEL"
            )
        verified_models = self._verified_models_for(self.selected_provider)
        if (
            verified_models is not None
            and self.selected_model not in verified_models
        ):
            raise ValidationError(
                f"Model {self.selected_provider} yang tersimpan belum "
                "diverifikasi. Pilih model baru melalui /model list."
            )

        session_id = self._active_conversation_id
        created_session = False
        prompt = message

        history_enabled = (
            self.history_manager is not None
            and self.vault.is_unlocked
            and self.history_status == "active"
        )
        if not history_enabled:
            self._active_conversation_id = None
            self._active_conversation_provider = None
            session_id = None

        if history_enabled:
            if self._active_conversation_provider != self.selected_provider:
                session_id = None

            if session_id is None:
                title = message.strip().replace("\\n", " ")[:200]
                title = title or "Percakapan baru"
                session = self.session_manager.create(
                    self.selected_provider, title
                )
                session_id = session["id"]
                created_session = True
            else:
                context = self.history_manager.get_context(
                    session_id, limit=20
                )
                transcript = []
                remaining = 12000

                for item in context:
                    content = item["content"]
                    if len(content) > remaining:
                        content = content[-remaining:]
                    if not content:
                        continue

                    label = (
                        "Pengguna"
                        if item["role"] == "user"
                        else "Assistant"
                    )
                    transcript.append(label + ": " + content)
                    remaining -= len(content)
                    if remaining <= 0:
                        break

                if transcript:
                    prompt = (
                        "Riwayat percakapan sebelumnya:\\n"
                        + "\\n\\n".join(transcript)
                        + "\\n\\nPesan terbaru pengguna:\\n"
                        + message
                    )
                    if len(prompt) > ProviderRequest.MAX_MESSAGE_LENGTH:
                        prompt = prompt[-ProviderRequest.MAX_MESSAGE_LENGTH:]

        request = ProviderRequest(
            message=prompt,
            model=self.selected_model,
            conversation_id=session_id,
        )

        started = time.perf_counter()
        self.connection_status = "CHECKING"
        self.connection_detail = "Permintaan provider sedang diproses"
        self._render_connection_status()

        live_stream = self.interactive_terminal
        stream_started = False
        ui = getattr(self, "_conversation_ui", None)

        try:
            if live_stream and ui is not None:
                ui.begin_stream(
                    self._paint(f"{self.selected_provider} >", CYAN) + " "
                )
                stream_started = True
                try:
                    response = asyncio.run(
                        self.engine.send_stream(
                            self.selected_provider,
                            request,
                            ui.write_stream,
                        )
                    )
                finally:
                    ui.finish_stream()
            elif live_stream:
                width = max(
                    20,
                    min(shutil.get_terminal_size(fallback=(64, 24)).columns, 64) - 2,
                )
                sys.stdout.write(
                    self._paint(f"{self.selected_provider} >", CYAN) + " "
                )
                sys.stdout.flush()
                stream_started = True

                pending = ""
                column = 0

                def write_word(word):
                    nonlocal column
                    if not word:
                        return
                    parts = textwrap.wrap(
                        word,
                        width=width,
                        break_long_words=True,
                        break_on_hyphens=False,
                    ) or [word]
                    for part in parts:
                        if column and column + len(part) > width:
                            sys.stdout.write("\n")
                            column = 0
                        sys.stdout.write(self._paint(part, CYAN))
                        column += len(part)
                        if len(parts) > 1 and part != parts[-1]:
                            sys.stdout.write("\n")
                            column = 0

                def display_chunk(chunk):
                    nonlocal pending, column
                    pending += chunk
                    while pending:
                        index = next(
                            (i for i, char in enumerate(pending) if char.isspace()),
                            -1,
                        )
                        if index < 0:
                            break
                        write_word(pending[:index])
                        separator = pending[index]
                        if separator in "\r\n":
                            sys.stdout.write("\n")
                            column = 0
                        elif column:
                            if column + 1 > width:
                                sys.stdout.write("\n")
                                column = 0
                            else:
                                sys.stdout.write(" ")
                                column += 1
                        pending = pending[index + 1:]
                    sys.stdout.flush()

                response = asyncio.run(
                    self.engine.send_stream(
                        self.selected_provider,
                        request,
                        display_chunk,
                    )
                )
                write_word(pending)
                sys.stdout.write("\n")
                sys.stdout.flush()
            else:
                response = asyncio.run(
                    self.engine.send(self.selected_provider, request)
                )
        except Exception:
            if stream_started:
                if ui is not None:
                    ui.finish_stream()
                else:
                    sys.stdout.write("\n")
                    sys.stdout.flush()
            if created_session:
                self.session_manager.delete(session_id)
            self.connection_status = "OFFLINE"
            self.connection_detail = "Permintaan provider gagal"
            self.connected_provider = None
            self.connected_model = None
            self._render_connection_status()
            raise

        history_warning = None
        if self.history_manager is not None and not history_enabled:
            if not self.vault.is_unlocked:
                history_warning = (
                    "Vault terkunci; percakapan ini tidak disimpan ke History."
                )
            else:
                history_warning = (
                    "Migrasi HISTORY diperlukan; percakapan ini tidak "
                    "disimpan ke History."
                )
        if history_enabled:
            try:
                self.history_manager.add_exchange(
                    session_id,
                    message,
                    response.content,
                    response.provider,
                    response.model,
                )
            except Exception:
                if created_session:
                    try:
                        self.session_manager.delete(session_id)
                    except Exception:
                        pass
                self._active_conversation_id = None
                self._active_conversation_provider = None
                history_warning = (
                    "PERINGATAN: Respons provider berhasil diterima, "
                    "tetapi gagal disimpan ke History. Sesi aktif direset "
                    "agar konteks percakapan tidak keliru."
                )
            else:
                self._active_conversation_id = session_id
                self._active_conversation_provider = self.selected_provider

        self.connection_status = "ONLINE"
        self.connection_detail = "Respons provider berhasil diterima"
        self.connected_provider = response.provider
        self.connected_model = response.model
        self._render_connection_status()
        elapsed = time.perf_counter() - started

        if not live_stream:
            self.output(self._paint(f"{response.provider} >", CYAN))
            self.output(self._paint(self._wrap_response(response.content), CYAN))
        if history_warning:
            self.output(history_warning)
        metrics = [f"Waktu respons: {elapsed:.2f} detik"]

        usage = getattr(response, "usage", None)
        if usage is not None:
            token_fields = (
                ("input", usage.prompt_tokens),
                ("output", usage.completion_tokens),
                ("total", usage.total_tokens),
            )
            details = [
                f"{label}={value}"
                for label, value in token_fields
                if value is not None
            ]
            if details:
                metrics.append("Token: " + " | ".join(details))

        metrics_text = "\n".join(metrics)
        conversation_ui = getattr(self, "_conversation_ui", None)
        if conversation_ui is not None:
            conversation_ui.write(metrics_text, compact=True)
        else:
            self.output(metrics_text)

    def _history_command(self, action, session_id=None):
        if self.session_manager is None or self.history_manager is None:
            raise ValidationError(
                "History belum tersedia pada engine yang diinjeksi. "
                "Sediakan SQLiteDatabase saat membuat NexusApplication."
            )
        if not self.vault.is_unlocked:
            raise ValidationError("Buka Vault terlebih dahulu untuk mengakses History.")
        if self.history_status != "active":
            raise ValidationError(
                "Migrasi HISTORY diperlukan sebelum riwayat dapat diakses."
            )

        if action == "list":
            sessions = self.session_manager.list_sessions()
            if not sessions:
                self.output("Belum ada riwayat percakapan.")
                return

            for item in sessions:
                self.output(
                    f"{item['id']} | {item['provider']} | "
                    f"{item['title']} | {item['message_count']} pesan | "
                    f"{item['updated_at']}"
                )
            return

        if action == "show":
            session = self.session_manager.get(session_id)
            if session is None:
                raise ValidationError("Sesi percakapan tidak ditemukan.")

            self.output(
                f"Sesi {session['id']} | {session['provider']} | "
                f"{session['title']}"
            )
            for item in self.history_manager.get_messages(session_id):
                label = (
                    "Pengguna"
                    if item["role"] == "user"
                    else "Assistant"
                )
                self.output(
                    f"[{item['created_at']}] {label}: {item['content']}"
                )
            return

        if action == "continue":
            session = self.session_manager.get(session_id)
            if session is None:
                raise ValidationError("Sesi percakapan tidak ditemukan.")

            if session["provider"] not in self.engine.list_providers():
                raise ValidationError(
                    "Provider sesi tidak tersedia pada aplikasi ini."
                )

            if self.selected_provider != session["provider"]:
                raise ValidationError(
                    f"Sesi ini milik provider '{session['provider']}'. "
                    f"Pilih dahulu dengan /provider select "
                    f"{session['provider']}."
                )

            latest_model = self.history_manager.latest_model(session_id)
            if latest_model:
                verified_models = self._verified_models_for(
                    self.selected_provider
                )
                if (
                    verified_models is not None
                    and latest_model not in verified_models
                ):
                    raise ValidationError(
                        f"Model sesi {self.selected_provider} tidak lagi "
                        "terverifikasi; pilih model terverifikasi sebelum "
                        "melanjutkan."
                    )

                self.selected_model = latest_model
                self.config.update(default_model=latest_model)

            self._active_conversation_id = session_id
            self._active_conversation_provider = session["provider"]
            self.output(f"Sesi dilanjutkan: {session_id}")
            return

        if action == "delete":
            deleted = self.session_manager.delete(session_id)
            if not deleted:
                self.output("Sesi tidak ditemukan.")
                return

            if self._active_conversation_id == session_id:
                self._active_conversation_id = None
                self._active_conversation_provider = None

            self.output("Sesi dan seluruh pesannya telah dihapus.")
            return

        raise ValidationError("Operasi History tidak dikenal.")

    def handle_line(self, line):
        text = line.strip()
        if not text:
            return

        if not text.startswith("/"):
            self._chat(text)
            return

        command = self.commands.parse(text)
        args = command.args

        if command.name == "help":
            self._help()
        elif command.name == "status":
            self._status()
        elif command.name == "providers":
            self.output(", ".join(self.engine.list_providers()))
        elif command.name == "provider":
            if args[0] == "list":
                self.output(", ".join(self.engine.list_providers()))
            else:
                self._select_provider(args[1])
        elif command.name == "model":
            if args[0] == "list":
                self._list_gemini_models()
            else:
                self._select_model(args[1])
        elif command.name == "vault":
            self._vault_command(*args)
        elif command.name == "history":
            self._history_command(*args)
        elif command.name == "exit":
            self.running = False
        else:
            raise ValidationError(
                "Perintah ini belum tersedia pada Testing Shell."
            )

    def run(self):
        try:
            while self.running:
                self._clear_screen()
                self.render_header()
                self._show_main_menu()
                try:
                    prompt = f"{MINT}Pilihan > " if self.color else "Pilihan > "
                    try:
                        choice = self.input_fn(prompt).strip()
                    finally:
                        if self.color and self.interactive_terminal:
                            sys.stdout.write(RESET)
                            sys.stdout.flush()
                except (EOFError, KeyboardInterrupt, StopIteration):
                    self.output("")
                    break

                try:
                    if choice == "1":
                        self._conversation()
                    elif choice == "2":
                        self._clear_screen()
                        self._menu_vault()
                    elif choice == "3":
                        self._clear_screen()
                        self._menu_provider()
                    elif choice == "4":
                        self._clear_screen()
                        self._status()
                        try:
                            self.input_fn("Tekan Enter untuk kembali ke menu...")
                        except (EOFError, KeyboardInterrupt, StopIteration):
                            pass
                    elif choice == "5":
                        self._clear_screen()
                        self._help_menu()
                    elif choice == "0":
                        self.running = False
                    elif choice.startswith("/"):
                        self.handle_line(choice)
                    elif choice:
                        self.output("Tidak ada pilihan.")
                except (CyhoeddussError, ValueError, StopIteration) as exc:
                    self.output(f"Error: {exc}")
        finally:
            self.vault.close()
            self.output("CYHOEDDUSS NEXUS ditutup.")


def main():
    NexusApplication().run()


if __name__ == "__main__":
    main()
