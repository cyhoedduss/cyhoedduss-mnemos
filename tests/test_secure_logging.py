import json
import os
import stat

import pytest

from cyhoedduss.errors import CyhoeddussError
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from cyhoedduss.secure_logging import SecureRotatingFileHandler, _open_audit_directory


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


class LoggingError(CyhoeddussError):
    """Secure logging failure."""


class AuditLogger:
    """Restricted operational audit logger."""

    def __init__(self, path=None):
        self.path = Path(path) if path else (
            Path.home() / ".local" / "state" /
            "cyhoedduss" / "audit.log"
        )

        self._logger = logging.Logger(
            f"cyhoedduss.audit.{self.path}",
            logging.INFO,
        )
        self._logger.propagate = False
        self._closed = False

        try:
            parent_fd = _open_audit_directory(
                self.path.parent,
                create=True,
            )
            os.close(parent_fd)

            handler = SecureRotatingFileHandler(
                self.path,
                maxBytes=1_000_000,
                backupCount=3,
                encoding="utf-8",
            )
            handler.setFormatter(logging.Formatter("%(message)s"))
            self._logger.addHandler(handler)

        except OSError:
            self.close()
            raise LoggingError(
                "Unable to initialize audit logging."
            ) from None

    def log_event(
        self,
        event: str,
        *,
        provider: str | None = None,
        status: str | None = None,
    ) -> None:
        if self._closed:
            raise LoggingError("Audit logger is closed.")

        if not isinstance(event, str) or event not in ALLOWED_EVENTS:
            raise LoggingError("Unsupported audit event.")

        if provider is not None:
            if (
                not isinstance(provider, str)
                or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", provider)
            ):
                raise LoggingError("Invalid provider identifier.")

        if status is not None:
            if (
                not isinstance(status, str)
                or status not in {"success", "failure", "denied"}
            ):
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
        except (OSError, ValueError):
            raise LoggingError(
                "Unable to write audit event."
            ) from None

    def close(self) -> None:
        if self._closed:
            return

        for handler in self._logger.handlers[:]:
            self._logger.removeHandler(handler)
            handler.close()

        self._closed = True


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


def test_custom_parent_permissions_are_preserved(tmp_path):
    directory = tmp_path / "custom"
    directory.mkdir(mode=0o750)
    directory.chmod(0o750)

    path = directory / "audit.log"
    audit = AuditLogger(path)
    audit.log_event("app_started")
    audit.close()

    assert stat.S_IMODE(os.stat(directory).st_mode) == 0o750


def test_symlink_audit_file_rejected(tmp_path):
    target = tmp_path / "target.log"
    target.write_text("protected data", encoding="utf-8")

    path = tmp_path / "audit.log"
    path.symlink_to(target)

    with pytest.raises(LoggingError):
        AuditLogger(path)

    assert target.read_text(encoding="utf-8") == "protected data"


@pytest.mark.parametrize("event", [None, [], {}, 123])
def test_invalid_event_types_rejected(tmp_path, event):
    audit = AuditLogger(tmp_path / "audit.log")

    try:
        with pytest.raises(LoggingError):
            audit.log_event(event)
    finally:
        audit.close()


@pytest.mark.parametrize("status", [[], {}, 123])
def test_invalid_status_types_rejected(tmp_path, status):
    audit = AuditLogger(tmp_path / "audit.log")

    try:

        with pytest.raises(LoggingError):
            audit.log_event("app_started", status=status)
    finally:
        audit.close()


def test_rotated_log_permissions_are_restricted(tmp_path):
    import stat

    path = tmp_path / "audit.log"
    audit = AuditLogger(path)

    try:
        for index in range(30000):
            audit.log_event("app_started", status="success")

        audit.close()

        backups = list(tmp_path.glob("audit.log.*"))
        assert backups

        for backup in backups:
            mode = stat.S_IMODE(backup.stat().st_mode)
            assert mode == 0o600
    finally:
        audit.close()


def test_log_write_failure_raises_logging_error(tmp_path, monkeypatch):
    audit = AuditLogger(tmp_path / "audit.log")
    handler = audit._logger.handlers[0]

    def fail_open():
        raise OSError("Simulated write failure")

    handler.stream.close()
    handler.stream = None
    monkeypatch.setattr(handler, "_open", fail_open)

    try:
        with pytest.raises(LoggingError):
            audit.log_event("app_started")
    finally:
        audit.close()


@pytest.mark.parametrize("mode", [0o770, 0o702, 0o777])
def test_insecure_audit_directory_permissions_rejected(tmp_path, mode):
    directory = tmp_path / "shared"
    directory.mkdir()
    directory.chmod(mode)

    try:
        with pytest.raises(LoggingError):
            AuditLogger(directory / "audit.log")
    finally:
        directory.chmod(0o700)


def test_hardlinked_audit_file_rejected(tmp_path, monkeypatch):
    import cyhoedduss.secure_logging as secure_logging
    path = tmp_path / "audit.log"
    original_fstat = os.fstat

    def simulated_hardlink(fd):
        metadata = original_fstat(fd)
        return os.stat_result((
            metadata.st_mode,
            metadata.st_ino,
            metadata.st_dev,
            2,
            metadata.st_uid,
            metadata.st_gid,
            metadata.st_size,
            metadata.st_atime,
            metadata.st_mtime,
            metadata.st_ctime,
        ))

    monkeypatch.setattr(
        secure_logging.os,
        "fstat",
        simulated_hardlink,
    )

    with pytest.raises(LoggingError):
        AuditLogger(path)

def test_hardlinked_audit_backup_rejected(tmp_path, monkeypatch):
    import cyhoedduss.secure_logging as secure_logging
    from pathlib import Path

    audit_path = tmp_path / "audit.log"
    backup_path = tmp_path / "audit.log.1"
    backup_path.write_text("protected backup", encoding="utf-8")
    original_content = backup_path.read_bytes()
    original_inode = backup_path.stat().st_ino
    original_mode = backup_path.stat().st_mode

    audit = AuditLogger(audit_path)
    handler = audit._logger.handlers[0]
    original_fstat = os.fstat

    def simulated_hardlink(fd):
        metadata = original_fstat(fd)
        if Path(f"/proc/self/fd/{fd}").resolve() == backup_path.resolve():
            return os.stat_result((
                metadata.st_mode,
                metadata.st_ino,
                metadata.st_dev,
                2,
                metadata.st_uid,
                metadata.st_gid,
                metadata.st_size,
                metadata.st_atime,
                metadata.st_mtime,
                metadata.st_ctime,
            ))
        return metadata

    monkeypatch.setattr(secure_logging.os, "fstat", simulated_hardlink)

    try:
        with pytest.raises(OSError):
            handler.doRollover()
    finally:
        audit.close()

    assert backup_path.exists()
    assert backup_path.read_bytes() == original_content
    assert backup_path.stat().st_ino == original_inode
    assert backup_path.stat().st_mode == original_mode


def test_failed_rotation_preserves_all_entry_permissions(tmp_path, monkeypatch):
    from pathlib import Path
    import cyhoedduss.secure_logging as secure_logging

    audit_path = tmp_path / "audit.log"
    backup_path = tmp_path / "audit.log.1"

    audit = AuditLogger(audit_path)
    audit.log_event("app_started", status="success")

    audit_path.chmod(0o640)
    backup_path.write_text("protected backup", encoding="utf-8")
    backup_path.chmod(0o644)

    original_active = audit_path.read_bytes()
    original_backup = backup_path.read_bytes()
    original_fstat = os.fstat

    def simulated_hardlink(fd):
        metadata = original_fstat(fd)
        if Path(f"/proc/self/fd/{fd}").resolve() == backup_path.resolve():
            return os.stat_result((
                metadata.st_mode,
                metadata.st_ino,
                metadata.st_dev,
                2,
                metadata.st_uid,
                metadata.st_gid,
                metadata.st_size,
                metadata.st_atime,
                metadata.st_mtime,
                metadata.st_ctime,
            ))
        return metadata

    monkeypatch.setattr(
        secure_logging.os,
        "fstat",
        simulated_hardlink,
    )

    try:
        handler = audit._logger.handlers[0]
        with pytest.raises(OSError):
            handler.doRollover()
    finally:
        audit.close()

    assert audit_path.read_bytes() == original_active
    assert backup_path.read_bytes() == original_backup
    assert stat.S_IMODE(audit_path.stat().st_mode) == 0o640
    assert stat.S_IMODE(backup_path.stat().st_mode) == 0o644


def test_rotation_permission_failure_rolls_back_previous_modes(tmp_path, monkeypatch):
    import cyhoedduss.secure_logging as secure_logging

    audit_path = tmp_path / "audit.log"
    backup_path = tmp_path / "audit.log.1"

    audit = AuditLogger(audit_path)
    audit.log_event("app_started", status="success")

    audit_path.chmod(0o640)
    backup_path.write_text("protected backup", encoding="utf-8")
    backup_path.chmod(0o644)

    original_active = audit_path.read_bytes()
    original_backup = backup_path.read_bytes()
    original_fchmod = os.fchmod
    calls = 0

    def fail_second_fchmod(fd, mode):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise PermissionError("simulated fchmod failure")
        return original_fchmod(fd, mode)

    monkeypatch.setattr(secure_logging.os, "fchmod", fail_second_fchmod)

    try:
        handler = audit._logger.handlers[0]
        with pytest.raises(PermissionError):
            handler.doRollover()
    finally:
        audit.close()

    assert calls == 3
    assert audit_path.read_bytes() == original_active
    assert backup_path.read_bytes() == original_backup
    assert stat.S_IMODE(audit_path.stat().st_mode) == 0o640
    assert stat.S_IMODE(backup_path.stat().st_mode) == 0o644



def test_fork_lock_reopen_failure_clears_inherited_descriptor(
    tmp_path, monkeypatch
):
    import cyhoedduss.secure_logging as secure_logging

    audit = AuditLogger(tmp_path / "audit.log")
    handler = audit._logger.handlers[0]
    parent_pid = handler._lock_pid
    original_open = secure_logging.os.open

    def fail_lock_open(path, *args, **kwargs):
        if path == f".{handler._base_name}.lock":
            raise PermissionError("Simulated child lock reopen failure")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(
        secure_logging.os,
        "getpid",
        lambda: parent_pid + 1,
    )
    monkeypatch.setattr(secure_logging.os, "open", fail_lock_open)

    try:
        with pytest.raises(PermissionError):
            handler._ensure_process_lock()

        assert handler._lock_fd == -1
    finally:
        audit.close()

def _multiprocess_audit_writer(path, count):
    audit = AuditLogger(path)
    try:
        for _ in range(count):
            audit.log_event("app_started", status="success")
    finally:
        audit.close()


def test_multiprocess_logging_rotation_integrity(tmp_path):
    import multiprocessing

    path = tmp_path / "audit.log"
    context = multiprocessing.get_context("spawn")
    processes = [
        context.Process(
            target=_multiprocess_audit_writer,
            args=(str(path), 8000),
        )
        for _ in range(2)
    ]

    for process in processes:
        process.start()

    for process in processes:
        process.join(timeout=120)

    for process in processes:
        if process.is_alive():
            process.terminate()
            process.join()
            pytest.fail("Audit writer process timed out.")

        assert process.exitcode == 0

    log_files = [path]
    log_files.extend(
        tmp_path / f"audit.log.{index}"
        for index in range(1, 4)
    )
    existing_files = [item for item in log_files if item.exists()]

    assert len(existing_files) >= 2

    total_records = 0
    for log_file in existing_files:
        assert stat.S_IMODE(log_file.stat().st_mode) == 0o600

        for line in log_file.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            assert record["event"] == "app_started"
            assert record["status"] == "success"
            total_records += 1

    assert total_records > 0
