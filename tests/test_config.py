import json
import pytest

from cyhoedduss.config import ConfigManager
from cyhoedduss.errors import ConfigError


def test_default_configuration(tmp_path):
    manager = ConfigManager(tmp_path / "config.json")
    settings = manager.load()

    assert settings["request_timeout"] == 30
    assert settings["smart_memory_enabled"] is False
    assert settings["log_level"] == "INFO"


def test_configuration_save_and_reload(tmp_path):
    path = tmp_path / "config.json"

    manager = ConfigManager(path)
    manager.update(
        default_provider="example",
        request_timeout=45,
        smart_memory_enabled=True,
    )

    reloaded = ConfigManager(path)
    settings = reloaded.load()

    assert settings["default_provider"] == "example"
    assert settings["request_timeout"] == 45
    assert settings["smart_memory_enabled"] is True


def test_unknown_setting_rejected(tmp_path):
    manager = ConfigManager(tmp_path / "config.json")

    with pytest.raises(ConfigError):
        manager.update(api_key="secret")


def test_invalid_timeout_rejected(tmp_path):
    manager = ConfigManager(tmp_path / "config.json")

    with pytest.raises(ConfigError):
        manager.update(request_timeout=999)


def test_invalid_configuration_file_rejected(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{invalid json", encoding="utf-8")

    manager = ConfigManager(path)

    with pytest.raises(ConfigError):
        manager.load()


def test_failed_update_preserves_existing_settings(tmp_path):
    manager = ConfigManager(tmp_path / "config.json")
    manager.update(request_timeout=45)

    with pytest.raises(ConfigError):
        manager.update(request_timeout=999)

    assert manager.get("request_timeout") == 45
