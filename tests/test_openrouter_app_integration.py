import pytest

from cyhoedduss.app import NexusApplication
from cyhoedduss.config import ConfigManager
from cyhoedduss.errors import ValidationError
from cyhoedduss.core import CoreEngine
from cyhoedduss.vault_session import VaultSessionManager


def make_openrouter_app(tmp_path, secret_fn, input_fn=lambda prompt: ""):
    vault = VaultSessionManager(tmp_path / "vault.json")
    engine = CoreEngine(vault_session_manager=vault)
    output = []

    app = NexusApplication(
        input_fn=input_fn,
        secret_fn=secret_fn,
        output=output.append,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        color=False,
    )
    app._discovery_cache_path = tmp_path / "model_discovery_cache.json"
    return app, vault, output


def test_openrouter_vault_add_and_remove(tmp_path):
    passphrase = "test-vault-passphrase"
    api_key = "offline-openrouter-test-key"
    values = iter([passphrase, passphrase, passphrase, api_key, passphrase])
    app, vault, output = make_openrouter_app(
        tmp_path, lambda prompt: next(values)
    )

    try:
        assert "openrouter" in app.engine.list_providers()

        app.handle_line("/vault init")
        app.handle_line("/vault add openrouter")

        assert vault.get("openrouter") == api_key
        assert api_key not in "\n".join(output)

        app.handle_line("/vault list")
        assert "openrouter" in "\n".join(output[-3:])

        app.handle_line("/vault remove openrouter")
        assert vault.get("openrouter") is None
    finally:
        vault.close()


def test_openrouter_menu_lists_verified_free_models_and_allows_selection(
    tmp_path,
):
    app, vault, output = make_openrouter_app(
        tmp_path,
        lambda prompt: "",
        input_fn=lambda prompt: "1",
    )

    try:
        app._select_provider("openrouter")
        app._menu_model()

        assert app.selected_model == app.VERIFIED_OPENROUTER_MODELS[0]
        assert app._verified_models_for("openrouter") == app.VERIFIED_OPENROUTER_MODELS
        assert any("Pilih model OpenRouter:" in line for line in output)
    finally:
        vault.close()


def test_openrouter_rejects_unverified_model_id(tmp_path):
    app, vault, _ = make_openrouter_app(
        tmp_path,
        lambda prompt: "",
    )

    try:
        app._select_provider("openrouter")
        with pytest.raises(ValidationError):
            app._select_model("google/gemma-4-31b-it:free")
    finally:
        vault.close()
