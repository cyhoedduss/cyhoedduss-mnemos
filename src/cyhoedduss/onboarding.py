"""3-step beginner-friendly onboarding wizard for CYHOEDDUSS-MNEMOS."""

from __future__ import annotations

from dataclasses import dataclass
import os
import shutil
import textwrap
from typing import Any, Callable


GOLD_BRIGHT = "\033[38;2;255;215;0m"
AMBER = "\033[38;2;255;176;0m"
GREEN = "\033[38;2;80;220;120m"
ORANGE = "\033[38;2;255;140;0m"
RED_BRIGHT = "\033[38;2;255;85;85m"
DIM = "\033[2m"
BOLD = "\033[1m"
RESET = "\033[0m"

WIZARD_PROVIDERS: tuple[tuple[str, str, str, bool], ...] = (
    ("powerbrain", "PowerBrain", "rekomendasi · tanpa API key", False),
    ("gemini", "Gemini", "Google AI · butuh API key", True),
    ("groq", "Groq", "Respons cepat · butuh API key", True),
    ("openrouter", "OpenRouter", "Banyak model · butuh API key", True),
)

WIZARD_UI_OPTIONS: tuple[tuple[str, str, str], ...] = (
    ("curses", "Curses UI", "Tampilan terminal interaktif & rapi."),
    ("plain", "Plain UI", "Teks sederhana & ringan untuk layar kecil."),
    ("web", "Web UI", "Chat lewat browser lokal di HP."),
)

WELCOME_DESCRIPTION = (
    "CYHOEDDUSS-MNEMOS adalah agent AI multi-provider yang dibekali tool dan "
    "skill untuk bantuan kerja sehari-hari, menjaga keamanan pengguna, dan "
    "gratis digunakan."
)


def _use_color() -> bool:
    return not bool(os.environ.get("NO_COLOR"))


def _style(text: str, color: str = GOLD_BRIGHT, *, bold: bool = False) -> str:
    if not _use_color():
        return text
    prefix = f"{BOLD}{color}" if bold else color
    return f"{prefix}{text}{RESET}"


def _gold(text: str, *, bold: bool = False) -> str:
    return _style(text, GOLD_BRIGHT, bold=bold)


def _amber(text: str, *, bold: bool = False) -> str:
    return _style(text, AMBER, bold=bold)


def _green(text: str, *, bold: bool = False) -> str:
    return _style(text, GREEN, bold=bold)


def _orange(text: str, *, bold: bool = False) -> str:
    return _style(text, ORANGE, bold=bold)


def _red_bold(text: str) -> str:
    return _style(text, RED_BRIGHT, bold=True)


def _dim(text: str) -> str:
    return _style(text, DIM)


def _term_width(explicit: int | None = None) -> int:
    if explicit is not None:
        return max(42, min(int(explicit), 64))
    return max(42, min(shutil.get_terminal_size(fallback=(56, 24)).columns, 64))


def _render_mnemos_header(
    output: Callable[[str], Any],
    *,
    version: str = "",
    width: int | None = None,
) -> None:
    """Fallback header when wizard is invoked without app's primary header_fn."""
    w = _term_width(width)
    inner = w - 2
    pad = 2
    content_w = max(20, inner - (pad * 2))

    title = "CYHOEDDUSS-MNEMOS"
    ver = str(version or "").strip()
    slogan = "Intelligent & Secure AI Provider Gateway"

    top_line = "╔" + ("═" * inner) + "╗"
    orn = " ✦ ◈ ✦ "
    left_b = (inner - len(orn)) // 2
    right_b = inner - len(orn) - left_b
    bot_line = "╚" + ("═" * left_b) + orn + ("═" * right_b) + "╝"

    def _row(
        left_plain: str,
        right_plain: str = "",
        left_styled: str | None = None,
        right_styled: str | None = None,
    ) -> str:
        if right_plain:
            gap = max(1, content_w - len(left_plain) - len(right_plain))
            lp = left_styled if left_styled is not None else left_plain
            rp = right_styled if right_styled is not None else right_plain
            body = (" " * pad) + lp + (" " * gap) + rp + (" " * pad)
        else:
            trimmed = left_plain[:content_w]
            tail = max(0, content_w - len(trimmed))
            lp = left_styled if left_styled is not None else trimmed
            body = (" " * pad) + lp + (" " * (tail + pad))
        return f"{_gold('║')}{body}{_gold('║')}"

    output(_gold(top_line))
    if ver:
        output(
            _row(
                title,
                ver,
                left_styled=_gold(title, bold=True),
                right_styled=_amber(ver),
            )
        )
    else:
        output(_row(title, left_styled=_gold(title, bold=True)))
    output(_row(slogan, left_styled=_amber(slogan)))
    output(_gold(bot_line))


def _render_summary_box(
    output: Callable[[str], Any],
    title: str,
    lines: list[str],
    *,
    width: int | None = None,
) -> None:
    w = _term_width(width)
    inner = w - 2
    top_inner = f"─ {title} "
    fill = max(0, inner - len(top_inner))
    output(_gold(f"╭{top_inner}{'─' * fill}╮", bold=True))
    for line in lines:
        trimmed = line[: max(0, inner - 2)]
        pad = max(0, inner - 2 - len(trimmed))
        output(f"{_gold('│')} {trimmed}{' ' * pad} {_gold('│')}")
    output(_gold(f"╰{'─' * inner}╯"))


@dataclass(frozen=True)
class OnboardingResult:
    completed: bool
    provider_id: str | None = None
    storage_agent_access: bool = False
    safety_mode: str = "safe"
    conversation_ui: str = "curses"
    connection_ok: bool | None = None
    message: str = ""


def _parse_provider_choice(raw: str) -> tuple[str, bool, bool]:
    text = str(raw or "").strip().lower()
    if text in {"", "1", "powerbrain"}:
        return "powerbrain", False, True
    if text in {"2", "gemini"}:
        return "gemini", True, True
    if text in {"3", "groq"}:
        return "groq", True, True
    if text in {"4", "openrouter"}:
        return "openrouter", True, True
    return "", False, False


def _parse_safety_mode(raw: str) -> str | None:
    text = str(raw or "").strip().lower()
    if text in {"0", "b", "back", "kembali"}:
        return "BACK"
    if text in {"", "1", "aman", "safe"}:
        return "safe"
    if text in {"2", "seimbang", "balanced"}:
        return "balanced"
    return None


def _parse_ui_choice(raw: str) -> str | None:
    text = str(raw or "").strip().lower()
    if text in {"0", "b", "back", "kembali"}:
        return "BACK"
    if text in {"", "1", "curses", "curses ui"}:
        return "curses"
    if text in {"2", "plain", "plain ui"}:
        return "plain"
    if text in {"3", "web", "web ui"}:
        return "web"
    return None


def _ui_label(ui_id: str) -> str:
    for uid, label, _desc in WIZARD_UI_OPTIONS:
        if uid == ui_id:
            return label
    return "Curses UI"


def run_onboarding_wizard(
    *,
    input_fn: Callable[[str], str],
    secret_fn: Callable[[str], str],
    output: Callable[[str], Any],
    save_api_key_fn: Callable[[str, str], None] | None = None,
    has_api_key_fn: Callable[[str], bool] | None = None,
    test_connection_fn: Callable[[str], tuple[bool, str]] | None = None,
    header_fn: Callable[[], Any] | None = None,
    clear_fn: Callable[[], Any] | None = None,
    version: str = "",
    width: int | None = None,
) -> OnboardingResult:
    w = _term_width(width)
    wrap_w = max(36, w - 4)

    def _has_key(pid: str) -> bool:
        if has_api_key_fn is None:
            return False
        try:
            return bool(has_api_key_fn(pid))
        except Exception:
            return False

    def _redraw_top(*, show_welcome: bool = False, summary_lines: list[str] | None = None, notice: str = "") -> None:
        if clear_fn is not None:
            clear_fn()
        if header_fn is not None:
            header_fn()
        else:
            _render_mnemos_header(output, version=version, width=w)
        output("")
        if show_welcome:
            output(_gold("Selamat datang di setup awal CYHOEDDUSS-MNEMOS!", bold=True))
            for line in textwrap.wrap(WELCOME_DESCRIPTION, width=wrap_w):
                output(f"  {line}")
            output(_dim("  3 langkah singkat · [0] kembali · Ctrl+C batal"))
        if summary_lines:
            for line in summary_lines:
                output(f"  {line}")
        if notice:
            output(f"  {notice}")

    provider_id = "powerbrain"
    safety_mode = "safe"
    conversation_ui = "curses"
    connection_ok: bool | None = None
    connection_note = ""
    notice = ""
    step = 1

    try:
        while True:
            if step == 1:
                _redraw_top(show_welcome=True, notice=notice)
                notice = ""

                output("\n" + _gold("[1/3] Pilih Provider AI Utama", bold=True))
                output(_amber("  Info: Jika ingin memakai provider ber-API key,"))
                output(_amber("  silakan siapkan API key terlebih dahulu."))
                output("")
                for idx, (pid, label, desc, need_key) in enumerate(WIZARD_PROVIDERS, 1):
                    badge = ""
                    if need_key and _has_key(pid):
                        badge = " · " + _gold("✓ key ada")
                    if pid == "powerbrain":
                        output(f"  {_green(f'[{idx}]', bold=True)} {_green(label, bold=True)}{badge}")
                        output(_green(f"      {desc}"))
                    else:
                        output(f"  {_gold(f'[{idx}]', bold=True)} {label}{badge}")
                        output(_dim(f"      {desc}"))

                raw_prov = input_fn(f"\nPilih {_gold('[1-4, default 1]')} > ")
                chosen_id, needs_key, valid = _parse_provider_choice(raw_prov)
                if not valid:
                    notice = _amber("! Pilihan tidak dikenal. Masukkan angka 1–4.")
                    continue

                provider_id = chosen_id
                already_has_key = _has_key(provider_id)

                if needs_key and not already_has_key:
                    api_key = str(
                        secret_fn(
                            f"  API key {provider_id} (Enter untuk batal) > "
                        )
                        or ""
                    ).strip()
                    if not api_key:
                        notice = _amber("! API key kosong. Silakan pilih provider lain atau coba lagi.")
                        continue
                    if save_api_key_fn is not None:
                        try:
                            saved = save_api_key_fn(provider_id, api_key)
                        except Exception as exc:
                            notice = _amber(f"! Gagal menyimpan API key ke Vault: {exc}")
                            continue
                        if saved is False:
                            notice = _amber("! API key gagal disimpan (Vault terkunci atau tidak siap).")
                            continue
                        already_has_key = True

                connection_ok = None
                connection_note = ""
                if test_connection_fn is not None and (not needs_key or already_has_key):
                    try:
                        ok, detail = test_connection_fn(provider_id)
                        connection_ok = bool(ok)
                        if ok:
                            connection_note = f" · OK ({detail})" if detail else " · OK"
                        else:
                            connection_note = f" · belum tersambung ({detail}), tetap bisa lanjut"
                    except Exception as exc:
                        connection_ok = False
                        connection_note = f" · cek dilewati ({exc})"

                step = 2
                continue

            if step == 2:
                summary = [
                    _gold("✓ ") + f"Provider : {provider_id}" + _dim(connection_note),
                ]
                _redraw_top(summary_lines=summary, notice=notice)
                notice = ""

                output("\n" + _gold("[2/3] Pilih Mode Keamanan", bold=True))
                output(f"  {_green('[1]', bold=True)} {_green('Aman', bold=True)} {_green('(default · disarankan)')}")
                output(_dim("      Selalu tanya sebelum ubah file atau akses data."))
                output(f"  {_orange('[2]', bold=True)} {_orange('Seimbang', bold=True)}")
                output(_dim("      Baca/cari file lokal otomatis; aksi berisiko"))
                output(_dim("      tetap minta ") + _red_bold("konfirmasi merah") + _dim("."))
                output(_dim("  [0] Kembali ke pilih provider"))

                raw_mode = input_fn(f"\nPilih {_gold('[1-2, default 1, 0 kembali]')} > ")
                parsed_mode = _parse_safety_mode(raw_mode)
                if parsed_mode == "BACK":
                    step = 1
                    continue
                if parsed_mode is None:
                    notice = _amber("! Pilihan tidak dikenal. Masukkan 1, 2, atau 0.")
                    continue

                safety_mode = parsed_mode
                step = 3
                continue

            if step == 3:
                mode_label = "Aman" if safety_mode == "safe" else "Seimbang"
                summary = [
                    _gold("✓ ") + f"Provider : {provider_id}" + _dim(connection_note),
                    _gold("✓ ") + f"Mode     : {mode_label}",
                ]
                _redraw_top(summary_lines=summary, notice=notice)
                notice = ""

                output("\n" + _gold("[3/3] Pilih Tampilan Percakapan (UI)", bold=True))
                for idx, (_uid, label, desc) in enumerate(WIZARD_UI_OPTIONS, 1):
                    if idx == 1:
                        output(f"  {_green(f'[{idx}]', bold=True)} {_green(label, bold=True)} {_green('(default)')}")
                    else:
                        output(f"  {_gold(f'[{idx}]', bold=True)} {label}")
                    output(_dim(f"      {desc}"))
                output(_dim("  [0] Kembali ke mode keamanan"))

                raw_ui = input_fn(f"\nPilih {_gold('[1-3, default 1, 0 kembali]')} > ")
                parsed_ui = _parse_ui_choice(raw_ui)
                if parsed_ui == "BACK":
                    step = 2
                    continue
                if parsed_ui is None:
                    notice = _amber("! Pilihan tidak dikenal. Masukkan 1, 2, 3, atau 0.")
                    continue

                conversation_ui = parsed_ui
                break

        mode_label = "Aman" if safety_mode == "safe" else "Seimbang"
        ui_name = _ui_label(conversation_ui)
        _redraw_top()
        _render_summary_box(
            output,
            "Konfigurasi Tersimpan",
            [
                f"Provider   : {provider_id}",
                f"Mode       : {mode_label}",
                f"UI Chat    : {ui_name}",
                "Storage    : Mati (diatur di setelan)",
                "Python     : Mati (bawaan, per skrip)",
            ],
            width=w,
        )

        output("\n" + _gold(f"Kamu akan masuk ke {ui_name}.", bold=True))
        output(_amber("Panduan ringkas:", bold=True))
        if conversation_ui == "web":
            output(f"  {_gold('Web UI', bold=True)}{' ' * 12}Klik pojok kanan atas untuk keluar")
        for cmd, desc in (
            ("/back", "Kembali ke setelan"),
            ("/exit", "Keluar dari aplikasi"),
            ("cyhoedduss", "Masuk kembali ke chat"),
            ("cyhoedduss setup", "Buka menu setelan"),
        ):
            pad = " " * max(1, 18 - len(cmd))
            output(f"  {_gold(cmd, bold=True)}{pad}{desc}")

        try:
            input_fn(f"\n{_gold('Tekan [Enter] untuk mulai percakapan > ')}")
        except (KeyboardInterrupt, EOFError, StopIteration):
            pass

        return OnboardingResult(
            completed=True,
            provider_id=provider_id,
            storage_agent_access=False,
            safety_mode=safety_mode,
            conversation_ui=conversation_ui,
            connection_ok=connection_ok,
            message="ok",
        )
    except (KeyboardInterrupt, EOFError, StopIteration):
        output("\n" + _amber("Setup awal dibatalkan. Jalankan 'cyhoedduss' lagi kapan saja."))
        return OnboardingResult(completed=False, message="cancelled")
