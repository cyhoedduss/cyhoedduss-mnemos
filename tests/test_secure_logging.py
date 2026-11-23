import json
import os
import stat

import pytest

from cyhoedduss.errors import LoggingError
from cyhoedduss.secure_logging import AuditLogger


def test_audit_event_written(tmp_path):
    path = tmp_path / "audit.log"
    audit = AuditLogger(path)

    audit.log_event(
        "provider_registered",
        provider="example",
        status="success",
    )
    audit.close()

    record = json.loads(path.read_text(encoding="utf-8"))

    assert record["event"] == "provider_registered"
    assert record["provider"] == "example"
    assert record["status"] == "success"
    assert "timestamp" in record


def test_unknown_event_rejected(tmp_path):
    audit = AuditLogger(tmp_path / "audit.log")

    with pytest.raises(LoggingError):
        audit.log_event("unknown_event")

    audit.close()


def test_invalid_provider_rejected(tmp_path):
    audit = AuditLogger(tmp_path / "audit.log")

    with pytest.raises(LoggingError):
        audit.log_event(
            "provider_registered",
            provider="invalid provider",
        )

    audit.close()


def test_invalid_status_rejected(tmp_path):
    audit = AuditLogger(tmp_path / "audit.log")

    with pytest.raises(LoggingError):
        audit.log_event("app_started", status="unknown")

    audit.close()


def test_log_file_permissions(tmp_path):
    path = tmp_path / "audit.log"
    audit = AuditLogger(path)
    audit.log_event("app_started")
    audit.close()

    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(tmp_path).st_mode) == 0o700


def test_arbitrary_message_cannot_be_logged(tmp_path):
    audit = AuditLogger(tmp_path / "audit.log")

    with pytest.raises(TypeError):
        audit.log_event(
            "app_started",
            message="sensitive information",
        )

    audit.close()
