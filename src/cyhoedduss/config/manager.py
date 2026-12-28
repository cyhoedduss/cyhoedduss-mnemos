import json
import os
import secrets
import stat
import tempfile
from pathlib import Path

from ..errors import ConfigError


DEFAULTS = {
    "default_provider": None,
    "default_model": None,
    "request_timeout": 30,
    "log_level": "INFO",
    "conversation_ui": "web",
    "telegram_allowed_user_id": None,
    "smart_memory_ai_extract": False,
    "smart_memory_auto_save": True,
    "global_smart_memory": False,
    "setup_completed": False,
    "agent_default_enabled": False,
    "agent_deep_mode": False,
    "smart_memory_providers": [],
    "history_allowed_providers": [],
    "storage_agent_access": False,
    "skill_nudge_enabled": True,
    "active_skill": None,
    "web_search_engine": "auto",
    "safety_mode": "safe",
}

ALLOWED_KEYS = set(DEFAULTS)
ALLOWED_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR"}
ALLOWED_SEARCH_ENGINES = {"auto", "duckduckgo", "tavily", "brave", "serper"}
ALLOWED_SAFETY_MODES = {"safe", "balanced"}
MAX_CONFIG_SIZE = 256 * 1024


def _reject_duplicate_keys(pairs):
    result = {}

    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate configuration key.")
        result[key] = value

    return result


def _reject_json_constant(value):
    raise ValueError("Invalid JSON numeric constant.")


def _open_config_directory(directory, create=False):
    """Open a trusted configuration directory without following symlinks."""
    target = Path(os.path.abspath(directory))
    anchors = {
        Path(os.path.abspath(Path.home())),
        Path(os.path.abspath(tempfile.gettempdir())),
    }

    matching = [
        anchor for anchor in anchors
        if target == anchor or anchor in target.parents
    ]
    if not matching:
        raise ConfigError("Configuration directory is outside trusted locations.")

    anchor = max(matching, key=lambda item: len(item.parts))
    flags = os.O_RDONLY
    flags |= getattr(os, "O_DIRECTORY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_CLOEXEC", 0)

    current_fd = os.open(anchor, flags)

    try:
        relative = target.relative_to(anchor)

        for component in relative.parts:
            try:
                next_fd = os.open(component, flags, dir_fd=current_fd)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(component, 0o700, dir_fd=current_fd)
                except FileExistsError:
                    pass
                next_fd = os.open(component, flags, dir_fd=current_fd)

            metadata = os.fstat(next_fd)
            if not stat.S_ISDIR(metadata.st_mode):
                os.close(next_fd)
                raise ConfigError("Configuration path must be a real directory.")

            if stat.S_IMODE(metadata.st_mode) & 0o022:
                os.close(next_fd)
                raise ConfigError("Configuration directory permissions are too broad.")

            os.close(current_fd)
            current_fd = next_fd

        result_fd = current_fd
        current_fd = None
        return result_fd

    finally:
        if current_fd is not None:
            os.close(current_fd)


class ConfigManager:
    """Validated JSON configuration with secure atomic file replacement."""

    def __init__(self, path=None):
        self.path = Path(path) if path else (
            Path.home() / ".config" / "cyhoedduss" / "config.json"
        )
        self._settings = DEFAULTS.copy()

    def _validate(self, settings):
        if not isinstance(settings, dict):
            raise ConfigError("Configuration must be a JSON object.")

        if any(not isinstance(key, str) for key in settings):
            raise ConfigError("Invalid configuration key.")

        unknown = set(settings) - ALLOWED_KEYS
        if unknown:
            raise ConfigError("Unknown configuration setting.")

        result = DEFAULTS.copy()
        result.update(settings)

        for key in ("default_provider", "default_model"):
            value = result[key]

            if value is not None:
                if not isinstance(value, str) or not value.strip():
                    raise ConfigError(f"Invalid {key}.")

                value = value.strip()

                if len(value) > 120 or "\x00" in value:
                    raise ConfigError(f"Invalid {key}.")

                try:
                    value.encode("utf-8")
                except UnicodeEncodeError:
                    raise ConfigError(f"Invalid {key}.") from None

                result[key] = value

        timeout = result["request_timeout"]

        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not 1 <= timeout <= 180
        ):
            raise ConfigError("Request timeout must be between 1 and 180.")

        if (
            not isinstance(result["log_level"], str)
            or result["log_level"] not in ALLOWED_LOG_LEVELS
        ):
            raise ConfigError("Invalid log level.")

        if result["conversation_ui"] not in (
            "plain",
            "curses",
            "web",
            "telegram",
        ):
            raise ConfigError("Invalid conversation UI.")

        allowed_uid = result["telegram_allowed_user_id"]
        if allowed_uid is not None and (
            isinstance(allowed_uid, bool)
            or not isinstance(allowed_uid, int)
            or allowed_uid <= 0
        ):
            raise ConfigError("Invalid Telegram allowed user ID.")

        if not isinstance(result["smart_memory_ai_extract"], bool):
            raise ConfigError("Invalid smart_memory_ai_extract setting.")

        if not isinstance(result["smart_memory_auto_save"], bool):
            raise ConfigError("Invalid smart_memory_auto_save setting.")

        if not isinstance(result["setup_completed"], bool):
            raise ConfigError("Invalid setup_completed setting.")

        if not isinstance(result["agent_default_enabled"], bool):
            raise ConfigError("Invalid agent_default_enabled setting.")

        if not isinstance(result["agent_deep_mode"], bool):
            raise ConfigError("Invalid agent_deep_mode setting.")

        if not isinstance(result["global_smart_memory"], bool):
            raise ConfigError("Invalid smart_memory_enabled setting.")

        providers_mem = result["smart_memory_providers"]
        if not isinstance(providers_mem, list) or any(
            not isinstance(item, str) or not item.strip() or len(item.strip()) > 64
            for item in providers_mem
        ):
            raise ConfigError("Invalid smart_memory_providers setting.")
        result["smart_memory_providers"] = list(dict.fromkeys(
            item.strip().lower() for item in providers_mem
        ))

        engine = result["web_search_engine"]
        if not isinstance(engine, str) or engine.strip().lower() not in ALLOWED_SEARCH_ENGINES:
            raise ConfigError("Invalid web_search_engine setting.")
        result["web_search_engine"] = engine.strip().lower()

        if not isinstance(result["storage_agent_access"], bool):
            raise ConfigError("Invalid storage_agent_access setting.")

        if not isinstance(result["skill_nudge_enabled"], bool):
            raise ConfigError("Invalid skill_nudge_enabled setting.")

        hp = result["history_allowed_providers"]
        if not isinstance(hp, list) or not all(isinstance(x, str) for x in hp):
            raise ConfigError("Invalid history_allowed_providers setting.")

        act = result["active_skill"]
        if act is not None and not isinstance(act, str):
            raise ConfigError("Invalid active_skill setting.")

        mode = result["safety_mode"]
        if not isinstance(mode, str) or mode.strip().lower() not in ALLOWED_SAFETY_MODES:
            raise ConfigError("Invalid safety_mode setting.")
        result["safety_mode"] = mode.strip().lower()

        return result

    def load(self):
        directory_fd = None
        file_fd = None

        try:
            directory_fd = _open_config_directory(self.path.parent)
            flags = os.O_RDONLY
            flags |= getattr(os, "O_NOFOLLOW", 0)
            flags |= getattr(os, "O_CLOEXEC", 0)
            flags |= getattr(os, "O_NONBLOCK", 0)
            file_fd = os.open(self.path.name, flags, dir_fd=directory_fd)

            metadata = os.fstat(file_fd)
            if not stat.S_ISREG(metadata.st_mode):
                raise ConfigError("Configuration must be a regular file.")

            if metadata.st_nlink != 1:
                raise ConfigError("Configuration file must not be hard-linked.")

            if stat.S_IMODE(metadata.st_mode) & 0o077:
                raise ConfigError(
                    "Configuration file permissions are too broad."
                )

            if metadata.st_size > MAX_CONFIG_SIZE:
                raise ConfigError("Configuration file is too large.")

            with os.fdopen(file_fd, "r", encoding="utf-8") as source:
                file_fd = None
                content = source.read(MAX_CONFIG_SIZE + 1)

            if len(content.encode("utf-8")) > MAX_CONFIG_SIZE:
                raise ConfigError("Configuration file is too large.")

            data = json.loads(
                content,
                object_pairs_hook=_reject_duplicate_keys,
                parse_constant=_reject_json_constant,
            )
            if isinstance(data, dict):
                data = {
                    key: value for key, value in data.items()
                    if key != "smart_memory_enabled"
                }
            candidate = self._validate(data)

        except FileNotFoundError:
            self._settings = DEFAULTS.copy()
            return self.get_all()
        except ConfigError:
            raise
        except (OSError, ValueError, UnicodeError):
            raise ConfigError(
                "Unable to read configuration file."
            ) from None
        finally:
            if file_fd is not None:
                os.close(file_fd)
            if directory_fd is not None:
                os.close(directory_fd)

        self._settings = candidate
        return self.get_all()

    def get(self, key):
        if not isinstance(key, str) or key not in ALLOWED_KEYS:
            raise ConfigError("Unknown configuration setting.")

        return self._settings[key]

    def get_all(self):
        return self._settings.copy()

    def update(self, **changes):
        candidate = self._validate({
            **self._settings,
            **changes,
        })

        self._save(candidate)
        return self.get_all()

    def _save(self, settings):
        directory_fd = None
        temporary_fd = None
        temporary_name = None

        try:
            directory_fd = _open_config_directory(
                self.path.parent,
                create=True,
            )

            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            flags |= getattr(os, "O_NOFOLLOW", 0)
            flags |= getattr(os, "O_CLOEXEC", 0)

            for _ in range(10):
                temporary_name = f".config-{secrets.token_hex(12)}.tmp"
                try:
                    temporary_fd = os.open(
                        temporary_name,
                        flags,
                        0o600,
                        dir_fd=directory_fd,
                    )
                    break
                except FileExistsError:
                    temporary_name = None

            if temporary_fd is None:
                raise OSError("Unable to create a unique temporary file.")

            os.fchmod(temporary_fd, 0o600)

            with os.fdopen(
                temporary_fd,
                "w",
                encoding="utf-8",
            ) as temporary:
                temporary_fd = None
                json.dump(settings, temporary, indent=2)
                temporary.write("\n")
                temporary.flush()
                os.fsync(temporary.fileno())

            os.replace(
                temporary_name,
                self.path.name,
                src_dir_fd=directory_fd,
                dst_dir_fd=directory_fd,
            )
            temporary_name = None

            # Replacement succeeded: memory now reflects the committed file.
            self._settings = settings.copy()

            os.fsync(directory_fd)

        except OSError:
            raise ConfigError("Unable to save configuration.") from None
        finally:
            if temporary_fd is not None:
                os.close(temporary_fd)

            if temporary_name is not None and directory_fd is not None:
                try:
                    os.unlink(temporary_name, dir_fd=directory_fd)
                except OSError:
                    pass

            if directory_fd is not None:
                os.close(directory_fd)
