import json
import pytest

from cyhoedduss.config import ConfigManager
from cyhoedduss.errors import ConfigError


def test_default_configuration(tmp_path):
    manager = ConfigManager(tmp_path / "config.json")
    settings = manager.load()

    assert settings["request_timeout"] == 30
    assert settings["log_level"] == "INFO"


def test_configuration_save_and_reload(tmp_path):
    path = tmp_path / "config.json"

    manager = ConfigManager(path)
    manager.update(
        default_provider="example",
        request_timeout=45,
    )

    reloaded = ConfigManager(path)
    settings = reloaded.load()

    assert settings["default_provider"] == "example"
    assert settings["request_timeout"] == 45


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


def test_duplicate_json_keys_rejected(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        '{"request_timeout":30,"request_timeout":45}',
        encoding="utf-8",
    )
    path.chmod(0o600)

    with pytest.raises(ConfigError):
        ConfigManager(path).load()


def test_oversized_configuration_rejected(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(" " * (256 * 1024 + 1), encoding="utf-8")
    path.chmod(0o600)

    with pytest.raises(ConfigError):
        ConfigManager(path).load()


def test_symlink_configuration_rejected(tmp_path):
    target = tmp_path / "target.json"
    target.write_text("{}", encoding="utf-8")
    target.chmod(0o600)

    path = tmp_path / "config.json"
    path.symlink_to(target)

    with pytest.raises(ConfigError):
        ConfigManager(path).load()


def test_insecure_configuration_permissions_rejected(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{}", encoding="utf-8")
    path.chmod(0o644)

    with pytest.raises(ConfigError):
        ConfigManager(path).load()


@pytest.mark.parametrize(
    "value",
    [
        "provider\x00name",
        "provider\ud800",
    ],
)
def test_invalid_provider_identifier_rejected(tmp_path, value):
    manager = ConfigManager(tmp_path / "config.json")

    with pytest.raises(ConfigError):
        manager.update(default_provider=value)


@pytest.mark.parametrize(
    "value",
    [
        [],
        {},
        123,
        None,
    ],
)
def test_invalid_log_level_type_rejected(tmp_path, value):
    manager = ConfigManager(tmp_path / "config.json")

    with pytest.raises(ConfigError):
        manager.update(log_level=value)


def test_boolean_timeout_rejected(tmp_path):
    manager = ConfigManager(tmp_path / "config.json")

    with pytest.raises(ConfigError):
        manager.update(request_timeout=True)


def test_failed_load_preserves_previous_settings(tmp_path):
    path = tmp_path / "config.json"
    manager = ConfigManager(path)
    manager.update(request_timeout=45)

    path.write_text(
        '{"request_timeout":30,"request_timeout":60}',
        encoding="utf-8",
    )
    path.chmod(0o600)

    with pytest.raises(ConfigError):
        manager.load()

    assert manager.get("request_timeout") == 45


def test_extremely_large_integer_timeout_rejected(tmp_path):
    manager = ConfigManager(tmp_path / "config.json")

    with pytest.raises(ConfigError):
        manager.update(request_timeout=10**1000)

def test_symlinked_parent_directory_rejected(tmp_path):
    real_directory = tmp_path / "real"
    nested_directory = real_directory / "sub"
    nested_directory.mkdir(parents=True, mode=0o700)

    linked_directory = tmp_path / "linked"
    linked_directory.symlink_to(real_directory, target_is_directory=True)

    manager = ConfigManager(linked_directory / "sub" / "config.json")

    with pytest.raises(ConfigError):
        manager.load()

def test_directory_fsync_failure_keeps_memory_consistent_with_disk(
    tmp_path, monkeypatch
):
    import json
    import cyhoedduss.config.manager as config_module

    path = tmp_path / "config.json"
    manager = ConfigManager(path)
    manager.update(request_timeout=45)

    original_fsync = config_module.os.fsync
    calls = 0

    def fail_directory_fsync(fd):
        nonlocal calls
        calls += 1

        if calls == 2:
            raise OSError("Simulated directory fsync failure")

        return original_fsync(fd)

    monkeypatch.setattr(config_module.os, "fsync", fail_directory_fsync)

    with pytest.raises(ConfigError):
        manager.update(request_timeout=60)

    assert json.loads(path.read_text())["request_timeout"] == 60
    assert manager.get("request_timeout") == 60


def test_legacy_smart_memory_setting_is_ignored_and_not_resaved(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        '{"smart_memory_enabled": "obsolete", "request_timeout": 45}',
        encoding="utf-8",
    )
    path.chmod(0o600)

    manager = ConfigManager(path)
    settings = manager.load()

    assert "smart_memory_enabled" not in settings
    assert settings["request_timeout"] == 45

    manager.update(log_level="DEBUG")

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert "smart_memory_enabled" not in saved
    assert saved["request_timeout"] == 45


def test_smart_memory_setting_cannot_be_updated(tmp_path):
    manager = ConfigManager(tmp_path / "config.json")

    with pytest.raises(ConfigError):
        manager.update(smart_memory_enabled=True)

def test_web_conversation_ui_setting_saves_and_reloads(tmp_path):
    path = tmp_path / "config.json"
    manager = ConfigManager(path)
    manager.load()

    manager.update(conversation_ui="web")

    assert ConfigManager(path).load()["conversation_ui"] == "web"
