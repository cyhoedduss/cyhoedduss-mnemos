import pytest

from cyhoedduss.app import NexusApplication
from cyhoedduss.config import ConfigManager
from cyhoedduss.core import CoreEngine
from cyhoedduss.errors import ValidationError
from cyhoedduss.vault_session import VaultSessionManager


class FakeVault:
    def __init__(self):
        self.state = type("State", (), {"value": "LOCKED"})()
        self.is_unlocked = False
        self.path = __import__("pathlib").Path("/nonexistent/test-vault")
        self.closed = False

    def close(self):
        self.closed = True

    def lock(self):
        self.state.value = "LOCKED"

    def list_providers(self):
        return []

    def get(self, provider):
        return None


def make_app(tmp_path, *, lines=(), secrets=(), engine=None):
    output = []
    line_iter = iter(lines)
    secret_iter = iter(secrets)
    app = NexusApplication(
        input_fn=lambda prompt: next(line_iter),
        secret_fn=lambda prompt: next(secret_iter),
        output=output.append,
        engine=engine or CoreEngine(vault_session_manager=FakeVault()),
        config=ConfigManager(tmp_path / "config.json"),
        vault=FakeVault(),
        color=False,
    )
    return app, output


def test_header_uses_nexus_identity_and_hint(tmp_path):
    app, output = make_app(tmp_path)
    app.render_header()
    rendered = "\n".join(output)
    assert "CYHOEDDUSS NEXUS" in rendered
    assert "Intelligent & Secure AI Provider Gateway" in rendered
    assert "Gunakan /help" in rendered


def test_help_does_not_advertise_memory_persona_or_history(tmp_path):
    app, output = make_app(tmp_path)
    app.handle_line("/help")
    rendered = "\n".join(output).lower()
    assert "/memory" not in rendered
    assert "/persona" not in rendered
    assert "/history" not in rendered
    assert "/provider select" in rendered


def test_provider_selection_is_explicit_and_persisted(tmp_path):
    app, output = make_app(tmp_path)
    app.handle_line("/provider select gemini")
    assert app.selected_provider == "gemini"
    assert app.config.get("default_provider") == "gemini"


def test_unknown_provider_is_rejected(tmp_path):
    app, _ = make_app(tmp_path)
    with pytest.raises(Exception):
        app.handle_line("/provider select unknown")


def test_chat_is_rejected_until_provider_selected(tmp_path):
    app, _ = make_app(tmp_path)
    with pytest.raises(ValidationError):
        app.handle_line("Hello")


def test_chat_is_rejected_until_model_selected(tmp_path):
    app, _ = make_app(tmp_path)
    app.handle_line("/provider select gemini")
    with pytest.raises(ValidationError):
        app.handle_line("Hello")


def test_status_reports_actual_selection_and_vault_state(tmp_path):
    app, output = make_app(tmp_path)
    app.handle_line("/status")
    rendered = "\n".join(output)
    assert "gemini" in rendered
    assert "Belum dipilih" in rendered
    assert "LOCKED" in rendered


def test_memory_commands_are_not_exposed_by_testing_shell(tmp_path):
    app, _ = make_app(tmp_path)
    with pytest.raises(ValidationError):
        app.handle_line("/memory list")


def test_exit_stops_loop(tmp_path):
    app, _ = make_app(tmp_path)
    app.handle_line("/exit")
    assert app.running is False


def test_vault_status_uses_session_state(tmp_path):
    app, output = make_app(tmp_path)
    app.handle_line("/vault status")
    assert output[-1] == "Vault: LOCKED"
