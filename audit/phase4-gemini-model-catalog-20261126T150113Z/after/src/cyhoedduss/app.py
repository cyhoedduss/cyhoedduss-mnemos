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
from .providers.gemini import GeminiProviderAdapter
from .providers.groq import GroqProviderAdapter
from .providers.openrouter import OpenRouterProviderAdapter
from .vault_session import VaultSessionManager


MINT = "\033[38;2;112;221;181m"
CYAN = "\033[38;2;85;199;232m"
RESET = "\033[0m"


class NexusApplication:
    """Small provider-testing shell; not the final NEXUS interface."""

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
    ):
        self.input_fn = input_fn
        self.secret_fn = secret_fn
        self.output = output or (lambda value="": print(value))
        self.config = config or ConfigManager()
        self.config.load()
        self.vault = vault or VaultSessionManager()
        self.engine = engine or CoreEngine(vault_session_manager=self.vault)
        self.commands = CommandProcessor()
        self.selected_provider = None
        self.selected_model = self.config.get("default_model")
        self.running = True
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
        if "openrouter" not in self.engine.list_providers():
            self.engine.register_provider(OpenRouterProviderAdapter())

    def _paint(self, value, color):
        if not self.color:
            return value
        return f"{color}{value}{RESET}"

    def _divider(self):
        width = shutil.get_terminal_size(fallback=(64, 24)).columns
        width = max(1, min(width, 64))
        self.output(self._paint("─" * width, CYAN))

    def render_header(self):
        self._divider()
        self.output(self._paint("CYHOEDDUSS NEXUS", MINT))
        self.output(self._paint(
            "Intelligent & Secure AI Provider Gateway", CYAN
        ))
        self._divider()
        self.output("Gunakan /help untuk perintah operasional.")

    def _help(self):
        self.output("Perintah NEXUS Testing:")
        self.output("  /help                 Tampilkan bantuan")
        self.output("  /status               Periksa status aktual")
        self.output("  /provider list        Daftar provider tersedia")
        self.output("  /provider select ID   Pilih provider")
        self.output("  /model list           Daftar model Gemini yang tersedia")
        self.output("  /model select NAMA    Pilih model")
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
        self.selected_provider = provider_id
        self.config.update(default_provider=provider_id)
        self.output(f"Provider dipilih: {provider_id}")

    def _select_model(self, model):
        if not model or len(model) > ProviderRequest.MAX_MODEL_LENGTH:
            raise ValidationError("Nama model tidak valid.")
        self.selected_model = model
        self.config.update(default_model=model)
        self.output(f"Model dipilih: {model}")

    def _list_gemini_models(self):
        if self.selected_provider != "gemini":
            raise ValidationError(
                "Pilih provider gemini terlebih dahulu."
            )
        if not self.vault.is_unlocked:
            raise ValidationError("Buka Vault terlebih dahulu.")

        credential = self.vault.get("gemini")
        if not isinstance(credential, str) or not credential:
            raise ValidationError(
                "API key Gemini tidak ditemukan di Vault."
            )

        adapter = self.engine.provider_registry.get("gemini")
        list_method = getattr(
            adapter, "list_models_authenticated", None
        )
        if not callable(list_method):
            raise ProviderError(
                "Gemini model catalogue is not supported."
            )

        payload = asyncio.run(list_method(credential))
        if not isinstance(payload, Mapping):
            raise ProviderError("Gemini returned an invalid model catalogue.")

        models = payload.get("models")
        if not isinstance(models, list):
            raise ProviderError("Gemini returned an invalid model list.")

        available = []
        for item in models:
            if not isinstance(item, Mapping):
                continue
            methods = item.get("supportedGenerationMethods")
            name = item.get("name")
            if (
                not isinstance(methods, list)
                or "generateContent" not in methods
                or not isinstance(name, str)
                or not name.startswith("models/")
            ):
                continue

            model_id = name[len("models/"):]
            if not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}",
                model_id,
            ):
                continue

            display = item.get("displayName")
            if not isinstance(display, str):
                display = model_id
            display = display.replace("\\r", " ").replace("\\n", " ")[:80]

            limits = []
            for field, label in (
                ("inputTokenLimit", "input"),
                ("outputTokenLimit", "output"),
            ):
                value = item.get(field)
                if (
                    isinstance(value, int)
                    and not isinstance(value, bool)
                    and value >= 0
                ):
                    limits.append(f"{label}≤{value:,}")

            available.append((model_id, display, limits))

        if not available:
            self.output(
                "Tidak ditemukan model Gemini yang mendukung generateContent."
            )
            return

        self.output(
            f"Model Gemini yang mendukung generateContent: {len(available)}"
        )
        for model_id, display, limits in sorted(available):
            suffix = " | " + " | ".join(limits) if limits else ""
            self.output(f"  {model_id} — {display}{suffix}")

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
        request = ProviderRequest(
            message=message,
            model=self.selected_model,
        )
        started = time.perf_counter()
        response = asyncio.run(
            self.engine.send(self.selected_provider, request)
        )
        elapsed = time.perf_counter() - started

        self.output(response.content)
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
                try:
                    line = self.input_fn(
                        self._paint("NEXUS > ", MINT)
                    )
                except (EOFError, KeyboardInterrupt):
                    self.output("")
                    break

                try:
                    self.handle_line(line)
                except (CyhoeddussError, ValueError) as exc:
                    self.output(f"Error: {exc}")
        finally:
            self.vault.close()
            self.output("NEXUS Testing Shell ditutup.")


def main():
    NexusApplication().run()


if __name__ == "__main__":
    main()
