"""Unit tests for the redesigned 3-step onboarding wizard."""

from cyhoedduss.config.manager import ConfigManager
from cyhoedduss.onboarding import run_onboarding_wizard


def test_wizard_full_flow_with_hidden_key_and_web_ui():
    inputs = iter(["2", "2", "3", ""])
    secrets = iter(["sk-test-secret-123"])
    saved = []
    keys = set()
    out = []

    res = run_onboarding_wizard(
        input_fn=lambda _p="": next(inputs),
        secret_fn=lambda _p="": next(secrets),
        output=out.append,
        save_api_key_fn=lambda pid, key: (saved.append((pid, key)), keys.add(pid)),
        has_api_key_fn=lambda pid: pid in keys,
        test_connection_fn=lambda pid: (True, f"{pid} siap"),
        version="v3.7.8",
        width=58,
    )
    rendered = "\n".join(out)
    assert res.completed is True
    assert res.provider_id == "gemini"
    assert res.storage_agent_access is False
    assert res.safety_mode == "balanced"
    assert res.conversation_ui == "web"
    assert res.connection_ok is True
    assert saved == [("gemini", "sk-test-secret-123")]
    assert "sk-test-secret-123" not in rendered
    assert "CYHOEDDUSS-MNEMOS" in rendered
    assert "✦ ◈ ✦" in rendered
    assert "multi-provider" in rendered
    assert "gratis digunakan" in rendered
    assert "hermes" not in rendered.lower()
    assert "Klik pojok kanan atas untuk keluar" in rendered
    assert "/back" in rendered
    assert "/exit" in rendered
    assert "cyhoedduss setup" in rendered
    assert "Python     : Mati" in rendered


def test_wizard_defaults_powerbrain_safe_curses_and_handles_failed_probe():
    inputs = iter(["", "", ""])
    out = []

    res = run_onboarding_wizard(
        input_fn=lambda _p="": next(inputs),
        secret_fn=lambda _p="": "",
        output=out.append,
        test_connection_fn=lambda _pid: (False, "offline"),
        width=58,
    )
    rendered = "\n".join(out)
    assert res.completed is True
    assert res.provider_id == "powerbrain"
    assert res.storage_agent_access is False
    assert res.safety_mode == "safe"
    assert res.conversation_ui == "curses"
    assert res.connection_ok is False
    assert "tetap bisa lanjut" in rendered
    assert "Klik pojok kanan atas" not in rendered
    assert "Curses UI" in rendered
    assert "Plain UI" in rendered
    assert "Web UI" in rendered
    assert "hermes" not in rendered.lower()


def test_wizard_back_navigation_and_plain_ui():
    inputs = iter(["9", "2", "0", "2", "2", "0", "2", "2", ""])
    secrets = iter(["sk-back-test"])
    keys = set()
    out = []

    res = run_onboarding_wizard(
        input_fn=lambda _p="": next(inputs),
        secret_fn=lambda _p="": next(secrets),
        output=out.append,
        save_api_key_fn=lambda pid, _key: keys.add(pid),
        has_api_key_fn=lambda pid: pid in keys,
        width=58,
    )
    rendered = "\n".join(out)
    assert res.completed is True
    assert res.provider_id == "gemini"
    assert res.safety_mode == "balanced"
    assert res.conversation_ui == "plain"
    assert "✓ key ada" in rendered
    assert "Pilihan tidak dikenal" in rendered


def test_wizard_empty_api_key_retries_and_allows_fallback():
    inputs = iter(["2", "1", "1", "1", ""])
    secrets = iter([""])
    out = []

    res = run_onboarding_wizard(
        input_fn=lambda _p="": next(inputs),
        secret_fn=lambda _p="": next(secrets),
        output=out.append,
        has_api_key_fn=lambda _pid: False,
        width=58,
    )
    assert res.completed is True
    assert res.provider_id == "powerbrain"
    assert res.safety_mode == "safe"
    assert res.conversation_ui == "curses"
    assert "API key kosong" in "\n".join(out)


def test_wizard_cancel_does_not_complete():
    def _cancel(_p=""):
        raise KeyboardInterrupt()

    out = []
    res = run_onboarding_wizard(
        input_fn=_cancel,
        secret_fn=lambda _p="": "",
        output=out.append,
    )
    assert res.completed is False
    assert res.message == "cancelled"


def test_config_persists_safety_mode_and_ui(tmp_path):
    cfg_path = tmp_path / "config.json"
    cfg = ConfigManager(cfg_path)
    cfg.load()
    assert cfg.get("safety_mode") == "safe"

    cfg.update(safety_mode="balanced", conversation_ui="web")
    reloaded = ConfigManager(cfg_path)
    reloaded.load()
    assert reloaded.get("safety_mode") == "balanced"
    assert reloaded.get("conversation_ui") == "web"
