"""3-step beginner-friendly onboarding wizard for CYHOEDDUSS-MNEMOS (v3.7.2)."""

from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Any, Callable


GOLD_BRIGHT = "\033[38;2;245;166;35m"
BOLD = "\033[1m"
RESET = "\033[0m"

WIZARD_PROVIDERS: tuple[tuple[str, str, bool], ...] = (
    ("gemini", "Gemini (Google AI)", True),
    ("groq", "Groq (cepat & gratis tier)", True),
    ("openrouter", "OpenRouter (banyak model)", True),
    ("powerbrain", "PowerBrain (tanpa API key)", False),
)


def _gold(text: str, *, bold: bool = False) -> str:
    if os.environ.get("NO_COLOR"):
        return text
    prefix = f"{BOLD}{GOLD_BRIGHT}" if bold else GOLD_BRIGHT
    return f"{prefix}{text}{RESET}"


@dataclass(frozen=True)
class OnboardingResult:
    completed: bool
    provider_id: str | None = None
    storage_agent_access: bool = False
    safety_mode: str = "safe"
    connection_ok: bool | None = None
    message: str = ""


def _parse_provider_choice(raw: str) -> tuple[str, bool]:
    text = str(raw or "").strip().lower()
    if text in {"1", "gemini"}:
        return "gemini", True
    if text in {"2", "groq"}:
        return "groq", True
    if text in {"3", "openrouter"}:
        return "openrouter", True
    return "powerbrain", False


def _parse_yes_no_default_no(raw: str) -> bool:
    return str(raw or "").strip().lower() in {"1", "y", "ya", "yes"}


def _parse_safety_mode(raw: str) -> str:
    text = str(raw or "").strip().lower()
    if text in {"2", "seimbang", "balanced"}:
        return "balanced"
    return "safe"


def run_onboarding_wizard(
    *,
    input_fn: Callable[[str], str],
    secret_fn: Callable[[str], str],
    output: Callable[[str], Any],
    save_api_key_fn: Callable[[str, str], None] | None = None,
    has_api_key_fn: Callable[[str], bool] | None = None,
    test_connection_fn: Callable[[str], tuple[bool, str]] | None = None,
) -> OnboardingResult:
    output(_gold("Setup awal CYHOEDDUSS-MNEMOS (3 langkah singkat):", bold=True))

    try:
        output("\n" + _gold("[1/3] Pilih provider AI utama:", bold=True))
        for idx, (_pid, label, _need_key) in enumerate(WIZARD_PROVIDERS, 1):
            output(f"  {_gold(f'[{idx}]')} {label}")
        raw_prov = input_fn(f"Pilih {_gold('[1-4, default 4]')} > ")
        provider_id, needs_key = _parse_provider_choice(raw_prov)

        connection_ok: bool | None = None
        already_has_key = False
        if has_api_key_fn is not None:
            try:
                already_has_key = bool(has_api_key_fn(provider_id))
            except Exception:
                already_has_key = False

        if needs_key and not already_has_key:
            api_key = str(secret_fn(f"API key {provider_id} (input tersembunyi, kosongkan untuk lewati) > ") or "").strip()
            if api_key and save_api_key_fn is not None:
                save_api_key_fn(provider_id, api_key)
                already_has_key = True

        if test_connection_fn is not None and (not needs_key or already_has_key):
            try:
                ok, detail = test_connection_fn(provider_id)
                connection_ok = bool(ok)
                if ok:
                    output(f"Tes koneksi '{provider_id}': OK ({detail})" if detail else f"Tes koneksi '{provider_id}': OK")
                else:
                    output(f"Tes koneksi '{provider_id}': belum tersambung ({detail}). Kamu tetap bisa lanjut.")
            except Exception as exc:
                connection_ok = False
                output(f"Tes koneksi '{provider_id}' dilewati ({exc}).")

        output("\n" + _gold("[2/3] Izinkan asisten membaca & membantu merapikan file di folder storage kamu?", bold=True))
        raw_storage = input_fn(f"{_gold('[1]')} Ya  {_gold('[2]')} Nanti saja (default) > ")
        storage_access = _parse_yes_no_default_no(raw_storage)

        output("\n" + _gold("[3/3] Pilih mode keamanan:", bold=True))
        output(f"  {_gold('[1]')} Aman (disarankan) — selalu tanya sebelum ubah file atau buka data pribadi.")
        output(f"  {_gold('[2]')} Seimbang — baca & cari file otomatis; data pribadi & aksi berisiko tetap tanya.")
        raw_mode = input_fn(f"{_gold('[1]')} Aman  {_gold('[2]')} Seimbang (default 1) > ")
        safety_mode = _parse_safety_mode(raw_mode)

        mode_label = "Aman" if safety_mode == "safe" else "Seimbang"
        storage_label = "Aktif" if storage_access else "Mati"
        output(
            f"\n{_gold('Selesai!', bold=True)} Provider: {provider_id} · Storage: {storage_label} · "
            f"Mode: {mode_label} · Eksekusi Python: Mati (bawaan)."
        )
        return OnboardingResult(
            completed=True,
            provider_id=provider_id,
            storage_agent_access=storage_access,
            safety_mode=safety_mode,
            connection_ok=connection_ok,
            message="ok",
        )
    except (KeyboardInterrupt, EOFError, StopIteration):
        output("\nSetup awal dibatalkan. Kamu bisa melanjutkannya saat membuka aplikasi lagi.")
        return OnboardingResult(completed=False, message="cancelled")
