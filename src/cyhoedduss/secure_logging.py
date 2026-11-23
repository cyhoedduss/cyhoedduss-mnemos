import json
import logging
import os
import re
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .errors import LoggingError


ALLOWED_EVENTS = {
    "app_started",
    "config_loaded",
    "provider_registered",
    "provider_request_succeeded",
    "provider_request_failed",
    "persona_created",
    "persona_updated",
    "persona_deleted",
    "memory_created",
    "memory_updated",
    "memory_deleted",
}


class AuditLogger:
    """Restricted operational audit logger."""

    def __init__(self, path=None):
        self.path = Path(path) if path else (
            Path.home() / ".local" / "state" /
            "cyhoedduss" / "audit.log"
        )

        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
            mode=0o700,
        )
        os.chmod(self.path.parent, 0o700)

        name = f"cyhoedduss.audit.{self.path.resolve()}"
        self._logger = logging.getLogger(name)
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = False

        for old_handler in self._logger.handlers[:]:
            old_handler.close()
            self._logger.removeHandler(old_handler)

        try:
            handler = RotatingFileHandler(
                self.path,
                maxBytes=1_000_000,
                backupCount=3,
                encoding="utf-8",
            )
            os.chmod(self.path, 0o600)
            handler.setFormatter(logging.Formatter("%(message)s"))
            self._logger.addHandler(handler)
        except OSError:
            raise LoggingError("Unable to initialize audit logging.") from None

    def log_event(
        self,
        event: str,
        *,
        provider: str | None = None,
        status: str | None = None,
    ) -> None:
        if event not in ALLOWED_EVENTS:
            raise LoggingError("Unsupported audit event.")

        if provider is not None:
            if (
                not isinstance(provider, str)
                or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", provider)
            ):
                raise LoggingError("Invalid provider identifier.")

        if status is not None and status not in {
            "success", "failure", "denied"
        }:
            raise LoggingError("Invalid audit status.")

        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event": event,
        }

        if provider is not None:
            record["provider"] = provider

        if status is not None:
            record["status"] = status

        try:
            self._logger.info(
                json.dumps(record, separators=(",", ":"))
            )
        except OSError:
            raise LoggingError("Unable to write audit event.") from None

    def close(self) -> None:
        for handler in self._logger.handlers[:]:
            handler.close()
            self._logger.removeHandler(handler)
