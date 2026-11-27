"""Native Termux testing shell for CYHOEDDUSS NEXUS."""

import asyncio
import getpass
import re
import shutil
import sys
import time
from collections.abc import Mapping

from .commands import CommandProcessor
from .config import ConfigManager
from .core import CoreEngine
from .errors import CyhoeddussError, ProviderError, ValidationError
from .models import ProviderRequest
from .persona.manager import PersonaManager
from .history.manager import HistoryManager, SessionManager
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
        self.session_manager = (
            SessionManager(database) if database is not None else None
        )
        self.history_manager = (
            HistoryManager(database) if database is not None else None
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
        self._register_available_providers()

        configured = self.config.get("default_provider")
        if configured and configured in self.engine.list_providers():
            self.selected_provider = configured

    def _register_available_providers(self):
        if "gemini" not in self.engine.list_providers():
            self.engine.register_provider(GeminiProviderAdapter())
        if "groq" not in self.engine.list_providers():
            self.engine.register_provider(GroqProviderAdapter())

    def _paint(self, value, color):
        if not self.color:
            return value
        return f"{color}{value}{RESET}"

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
        width = max(
            24,
            min(shutil.get_terminal_size(fallback=(64, 24)).columns, 64),
        )
        label = self._connection_label()
        if self.connection_status == "ONLINE":
            identity = (
                f"Provider: {self.connected_provider} | "
                f"Model: {self.connected_model}"
            )
        else:
            identity = self.connection_detail

        for line in (label, identity):
            rendered = line.rjust(width) if len(line) <= width else line
            self.output(self._paint(
                rendered,
                MINT if self.connection_status == "ONLINE"
                else CYAN if self.connection_status == "CHECKING"
                else "\\033[38;2;220;110;110m",
            ))

    def render_header(self):
        self._divider()
        self.output(self._paint("CYHOEDDUSS NEXUS", MINT))
        self._render_connection_status()
        self.output(self._paint(
            "Intelligent & Secure AI Provider Gateway", CYAN
        ))
        self._divider()
        self.output("Gunakan /help untuk perintah operasional.")

    def _show_main_menu(self):
        self.output("")
        self.output("Selamat datang!")
        self.output("")
        self.output(f"Provider : {self.selected_provider or 'Belum dipilih'}")
        self.output(f"Model    : {self.selected_model or 'Belum dipilih'}")
        self.output(f"Vault    : {self.vault.state.value}")
        self.output(f"Koneksi  : {self._connection_label()}")
        self.output("")
        self.output("1. Mulai percakapan")
        self.output("2. Pilih provider")
        self.output("3. Pilih model")
        self.output("4. Kelola API key")
        self.output("5. Status sistem")
        self.output("6. Bantuan")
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
        if choice.isdigit() and 1 <= int(choice) <= len(providers):
            choice = providers[int(choice) - 1]
        self._select_provider(choice)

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
        choice = self.input_fn("Vault > ").strip()

        actions = {
            "1": ("status",),
            "2": ("init",),
            "3": ("unlock",),
            "4": ("lock",),
            "7": ("list",),
        }
        if choice in actions:
            self._vault_command(*actions[choice])
        elif choice in ("5", "6"):
            providers = self.engine.list_providers()
            self.output("Pilih provider:")
            for index, provider in enumerate(providers, 1):
                self.output(f"{index}. {provider}")
            selected = self.input_fn("Provider > ").strip()
            if selected.isdigit() and 1 <= int(selected) <= len(providers):
                selected = providers[int(selected) - 1]
            if choice == "5":
                self._vault_command("add", selected)
            else:
                self._vault_command("remove", selected)

    def _conversation(self):
        if not self.selected_provider:
            raise ValidationError("Pilih provider terlebih dahulu.")
        if not self.selected_model:
            raise ValidationError("Pilih model terlebih dahulu.")

        self.output("Percakapan dimulai. Ketik /back untuk kembali ke menu.")
        while self.running:
            try:
                line = self.input_fn("Kamu > ")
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
        self.output(f"  Vault              : {self.vault.state.value}")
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
        self._render_connection_status()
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
        self._render_connection_status()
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

    def _vault_command(self, action, provider_id=None):
        if action == "status":
            self.output(f"Vault: {self.vault.state.value}")
            return

        if action == "init":
            if self.vault.path.exists():
                raise ValidationError(
                    "Vault sudah ada. Gunakan /vault unlock."
                )
            first = self.secret_fn("Buat passphrase Vault: ")
            second = self.secret_fn("Ulangi passphrase: ")
            self.vault.initialize(first, second)
            self.output("Vault berhasil dibuat dan dibuka.")
            return

        if action == "unlock":
            if self.vault.is_unlocked:
                self.output("Vault sudah terbuka.")
                return
            phrase = self.secret_fn("Passphrase Vault: ")
            self.vault.unlock(phrase)
            self.output("Vault berhasil dibuka.")
            return

        if action == "lock":
            self.vault.lock()
            self.output("Vault dikunci.")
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
                phrase = self.secret_fn("Passphrase Vault: ")
                self.vault.unlock(phrase)
            credential = self.secret_fn(
                f"API key untuk {provider_id}: "
            )
            self.vault.set(provider_id, credential)
            del credential
            self.output(f"Kredensial {provider_id} tersimpan.")
            return

        if action == "remove":
            self.engine.provider_registry.get(provider_id)
            phrase = self.secret_fn(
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

        if self.history_manager is not None:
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

        try:
            response = asyncio.run(
                self.engine.send(self.selected_provider, request)
            )
        except Exception:
            if created_session:
                self.session_manager.delete(session_id)
            self.connection_status = "OFFLINE"
            self.connection_detail = "Permintaan provider gagal"
            self.connected_provider = None
            self.connected_model = None
            self._render_connection_status()
            raise

        history_warning = None
        if self.history_manager is not None:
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

        self.output(response.content)
        if history_warning:
            self.output(history_warning)
        self.output(f"Waktu respons: {elapsed:.2f} detik")

        usage = getattr(response, "usage", None)
        if usage is not None:
            token_fields = (
                ("input", usage.prompt_tokens),
                ("output", usage.completion_tokens),
                ("thoughts", usage.thoughts_tokens),
                ("total", usage.total_tokens),
            )
            details = [
                f"{label}={value}"
                for label, value in token_fields
                if value is not None
            ]
            if details:
                self.output("Penggunaan token: " + " | ".join(details))

    def _history_command(self, action, session_id=None):
        if self.session_manager is None or self.history_manager is None:
            raise ValidationError(
                "History belum tersedia pada engine yang diinjeksi. "
                "Sediakan SQLiteDatabase saat membuat NexusApplication."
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
        self.render_header()
        try:
            while self.running:
                self._show_main_menu()
                try:
                    choice = self.input_fn("Pilihan > ").strip()
                except (EOFError, KeyboardInterrupt, StopIteration):
                    self.output("")
                    break

                try:
                    if choice == "1":
                        self._conversation()
                    elif choice == "2":
                        self._menu_provider()
                    elif choice == "3":
                        self._menu_model()
                    elif choice == "4":
                        self._menu_vault()
                    elif choice == "5":
                        self._status()
                    elif choice == "6":
                        self._help()
                    elif choice == "0":
                        self.running = False
                    elif choice.startswith("/"):
                        self.handle_line(choice)
                    elif choice:
                        self.output(
                            "Pilihan tidak dikenal. Masukkan angka 0 sampai 6."
                        )
                except (CyhoeddussError, ValueError, StopIteration) as exc:
                    self.output(f"Error: {exc}")
        finally:
            self.vault.close()
            self.output("CYHOEDDUSS NEXUS ditutup.")


def main():
    NexusApplication().run()


if __name__ == "__main__":
    main()
