"""Unit tests for MNEMOS v3.5.0 Step 3: 3-step onboarding wizard."""

from cyhoedduss.config.manager import ConfigManager
from cyhoedduss.onboarding import run_onboarding_wizard


def test_wizard_full_flow_with_hidden_key_and_probe():
    inputs = iter(["1", "1", "2"])
    secrets = iter(["sk-test-secret-123"])
    saved = []
    out = []

    res = run_onboarding_wizard(
        input_fn=lambda _p="": next(inputs),
        secret_fn=lambda _p="": next(secrets),
        output=out.append,
        save_api_key_fn=lambda pid, key: saved.append((pid, key)),
        has_api_key_fn=lambda _pid: False,
        test_connection_fn=lambda pid: (True, f"{pid} siap"),
    )
    assert res.completed is True
    assert res.provider_id == "gemini"
    assert res.storage_agent_access is True
    assert res.safety_mode == "balanced"
    assert res.connection_ok is True
    assert saved == [("gemini", "sk-test-secret-123")]
    assert "sk-test-secret-123" not in "\n".join(out)
    assert "Eksekusi Python: Mati" in "\n".join(out)


def test_wizard_defaults_safe_and_handles_failed_probe():
    inputs = iter(["", "", ""])
    out = []

    res = run_onboarding_wizard(
        input_fn=lambda _p="": next(inputs),
        secret_fn=lambda _p="": "",
        output=out.append,
        test_connection_fn=lambda _pid: (False, "offline"),
    )
    assert res.completed is True
    assert res.provider_id == "powerbrain"
    assert res.storage_agent_access is False
    assert res.safety_mode == "safe"
    assert res.connection_ok is False
    assert "tetap bisa lanjut" in "\n".join(out)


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


def test_config_persists_safety_mode(tmp_path):
    cfg_path = tmp_path / "config.json"
    cfg = ConfigManager(cfg_path)
    cfg.load()
    assert cfg.get("safety_mode") == "safe"

    cfg.update(safety_mode="balanced")
    reloaded = ConfigManager(cfg_path)
    reloaded.load()
    assert reloaded.get("safety_mode") == "balanced"
