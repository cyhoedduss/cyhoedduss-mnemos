import json
import os
import tempfile
from pathlib import Path

from ..errors import ConfigError


DEFAULTS = {
    "default_provider": None,
    "default_model": None,
    "request_timeout": 30,
    "smart_memory_enabled": False,
    "log_level": "INFO",
}

ALLOWED_KEYS = set(DEFAULTS)
ALLOWED_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR"}


class ConfigManager:
    """Validated JSON configuration with atomic file replacement."""

    def __init__(self, path=None):
        self.path = Path(path) if path else (
            Path.home() / ".config" / "cyhoedduss" / "config.json"
        )
        self._settings = DEFAULTS.copy()

    def _validate(self, settings):
        if not isinstance(settings, dict):
            raise ConfigError("Configuration must be a JSON object.")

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
                if len(value) > 120:
                    raise ConfigError(f"{key} exceeds allowed length.")
                result[key] = value.strip()

        timeout = result["request_timeout"]
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not 1 <= timeout <= 180
        ):
            raise ConfigError("Request timeout must be between 1 and 180.")

        if type(result["smart_memory_enabled"]) is not bool:
            raise ConfigError("Invalid Smart Memory setting.")

        if result["log_level"] not in ALLOWED_LOG_LEVELS:
            raise ConfigError("Invalid log level.")

        return result

    def load(self):
        if not self.path.exists():
            self._settings = DEFAULTS.copy()
            return self.get_all()

        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self._settings = self._validate(data)
        except ConfigError:
            raise
        except (OSError, ValueError):
            raise ConfigError("Unable to read configuration file.") from None

        return self.get_all()

    def get(self, key):
        if key not in ALLOWED_KEYS:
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
        self._settings = candidate
        return self.get_all()

    def _save(self, settings):
        temporary_path = None

        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=".config-",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
                os.fchmod(temporary.fileno(), 0o600)
                json.dump(settings, temporary, indent=2)
                temporary.write("\n")
                temporary.flush()
                os.fsync(temporary.fileno())

            os.replace(temporary_path, self.path)
            os.chmod(self.path, 0o600)

        except OSError:
            if temporary_path and temporary_path.exists():
                temporary_path.unlink(missing_ok=True)
            raise ConfigError("Unable to save configuration.") from None
