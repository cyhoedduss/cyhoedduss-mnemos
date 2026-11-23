import fcntl
import json
import logging
import os
import re
import stat
import tempfile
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


def _open_audit_directory(directory, create=False):
    """Open an audit directory beneath an approved, trusted anchor."""
    target = Path(os.path.abspath(directory))
    anchors = {
        Path(os.path.abspath(Path.home())),
        Path(os.path.abspath(tempfile.gettempdir())),
    }

    matches = []
    for anchor in anchors:
        try:
            relative = target.relative_to(anchor)
        except ValueError:
            continue
        matches.append((len(anchor.parts), anchor, relative))

    if not matches:
        raise OSError("Audit directory is outside approved storage roots.")

    _, anchor, relative = max(matches, key=lambda item: item[0])

    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    flags |= getattr(os, "O_CLOEXEC", 0)
    directory_fd = os.open(anchor, flags)

    try:
        anchor_info = os.fstat(directory_fd)
        if not stat.S_ISDIR(anchor_info.st_mode):
            raise OSError("Audit anchor must be a directory.")

        for component in relative.parts:
            if component in ("", ".", ".."):
                raise OSError("Invalid audit directory component.")

            try:
                next_fd = os.open(
                    component,
                    flags,
                    dir_fd=directory_fd,
                )
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(component, 0o700, dir_fd=directory_fd)
                except FileExistsError:
                    pass
                next_fd = os.open(
                    component,
                    flags,
                    dir_fd=directory_fd,
                )

            next_info = os.fstat(next_fd)
            if not stat.S_ISDIR(next_info.st_mode):
                os.close(next_fd)
                raise OSError("Audit path must resolve to a directory.")

            if stat.S_IMODE(next_info.st_mode) & 0o022:
                os.close(next_fd)
                raise OSError("Audit directory permissions are too broad.")

            os.close(directory_fd)
            directory_fd = next_fd

        info = os.fstat(directory_fd)
        if not stat.S_ISDIR(info.st_mode):
            raise OSError("Audit path must resolve to a directory.")
        if stat.S_IMODE(info.st_mode) & 0o022:
            raise OSError("Audit directory permissions are too broad.")

        result = directory_fd
        directory_fd = -1
        return result
    finally:
        if directory_fd >= 0:
            os.close(directory_fd)


class SecureRotatingFileHandler(RotatingFileHandler):
    """Directory-relative rotating handler with process-level locking."""

    def __init__(
        self,
        filename,
        mode="a",
        maxBytes=0,
        backupCount=0,
        encoding=None,
        delay=False,
        errors=None,
    ):
        absolute_path = os.path.abspath(filename)
        self._directory = os.path.dirname(absolute_path)
        self._base_name = os.path.basename(absolute_path)
        self._directory_fd = -1
        self._lock_fd = -1

        try:
            self._directory_fd = _open_audit_directory(
                self._directory,
                create=False,
            )

            directory_info = os.fstat(self._directory_fd)
            if not stat.S_ISDIR(directory_info.st_mode):
                raise OSError("Audit path must resolve to a directory.")

            if stat.S_IMODE(directory_info.st_mode) & 0o022:
                raise OSError("Audit directory permissions are too broad.")

            lock_flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW
            lock_flags |= getattr(os, "O_CLOEXEC", 0)

            self._lock_fd = os.open(
                f".{self._base_name}.lock",
                lock_flags,
                0o600,
                dir_fd=self._directory_fd,
            )

            lock_info = os.fstat(self._lock_fd)
            if not stat.S_ISREG(lock_info.st_mode):
                raise OSError("Audit lock must be a regular file.")
            if lock_info.st_nlink != 1:
                raise OSError("Audit lock must not have hard links.")

            os.fchmod(self._lock_fd, 0o600)
            self._lock_pid = os.getpid()

            super().__init__(
                filename,
                mode=mode,
                maxBytes=maxBytes,
                backupCount=backupCount,
                encoding=encoding,
                delay=delay,
                errors=errors,
            )
        except Exception:
            if self._lock_fd >= 0:
                os.close(self._lock_fd)
                self._lock_fd = -1
            if self._directory_fd >= 0:
                os.close(self._directory_fd)
                self._directory_fd = -1
            raise

    def _ensure_process_lock(self):
        current_pid = os.getpid()
        if self._lock_pid == current_pid:
            return

        # A forked child must acquire its own open-file description.
        if self._lock_fd >= 0:
            os.close(self._lock_fd)
            self._lock_fd = -1

        flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW
        flags |= getattr(os, "O_CLOEXEC", 0)

        fd = os.open(
            f".{self._base_name}.lock",
            flags,
            0o600,
            dir_fd=self._directory_fd,
        )

        try:
            metadata = os.fstat(fd)
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
                raise OSError("Audit lock file is not secure.")
            os.fchmod(fd, 0o600)
        except Exception:
            os.close(fd)
            self._lock_fd = -1
            raise

        self._lock_fd = fd
        self._lock_pid = current_pid

    def _open(self):
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW
        flags |= getattr(os, "O_CLOEXEC", 0)

        fd = os.open(
            self._base_name,
            flags,
            0o600,
            dir_fd=self._directory_fd,
        )

        try:
            metadata = os.fstat(fd)

            if not stat.S_ISREG(metadata.st_mode):
                raise OSError("Audit log must be a regular file.")

            if metadata.st_nlink != 1:
                raise OSError("Audit log must not have hard links.")

            os.fchmod(fd, 0o600)

            stream = os.fdopen(
                fd,
                self.mode,
                encoding=self.encoding,
                errors=self.errors,
            )
            fd = -1
            return stream
        finally:
            if fd >= 0:
                os.close(fd)

    def _close_stream(self):
        if self.stream is not None:
            self.stream.close()
            self.stream = None

    def _open_rotation_entries(self, names):
        """Open and validate all existing rotation entries before mutation."""
        flags = os.O_RDONLY | os.O_NOFOLLOW
        flags |= getattr(os, "O_CLOEXEC", 0)
        flags |= getattr(os, "O_NONBLOCK", 0)

        opened = {}

        try:
            for name in names:
                try:
                    fd = os.open(
                        name,
                        flags,
                        dir_fd=self._directory_fd,
                    )
                except FileNotFoundError:
                    continue

                opened[name] = fd
                metadata = os.fstat(fd)

                if not stat.S_ISREG(metadata.st_mode):
                    raise OSError("Audit log entries must be regular files.")

                if metadata.st_nlink != 1:
                    raise OSError("Audit log entries must not have hard links.")

            return opened

        except Exception:
            for fd in opened.values():
                os.close(fd)
            raise

    def _encoded_message_size(self, message):
        encoding = self.encoding or "utf-8"
        errors = self.errors or "strict"
        return len(message.encode(encoding, errors=errors))

    def _current_file_size(self):
        if self.stream is None:
            return 0
        return os.fstat(self.stream.fileno()).st_size

    def _rotate_locked(self):
        names = [self._base_name]
        names.extend(
            f"{self._base_name}.{index}"
            for index in range(1, self.backupCount + 1)
        )

        # Keep validated descriptors open while permissions are restricted.
        opened = self._open_rotation_entries(names)

        try:
            # No permissions are changed until every entry has passed.
            original_modes = {
                fd: stat.S_IMODE(os.fstat(fd).st_mode)
                for fd in opened.values()
            }
            changed = []

            try:
                for fd in opened.values():
                    os.fchmod(fd, 0o600)
                    changed.append(fd)
            except OSError:
                # Best-effort rollback if permission hardening fails midway.
                for fd in reversed(changed):
                    try:
                        os.fchmod(fd, original_modes[fd])
                    except OSError:
                        pass
                raise

            oldest = f"{self._base_name}.{self.backupCount}"
            if self.backupCount and oldest in opened:
                os.unlink(oldest, dir_fd=self._directory_fd)

            for index in range(self.backupCount - 1, 0, -1):
                source = f"{self._base_name}.{index}"
                destination = f"{self._base_name}.{index + 1}"

                if source in opened:
                    os.rename(
                        source,
                        destination,
                        src_dir_fd=self._directory_fd,
                        dst_dir_fd=self._directory_fd,
                    )

            if self.backupCount and self._base_name in opened:
                os.rename(
                    self._base_name,
                    f"{self._base_name}.1",
                    src_dir_fd=self._directory_fd,
                    dst_dir_fd=self._directory_fd,
                )
        finally:
            for fd in opened.values():
                os.close(fd)

    def shouldRollover(self, record):
        if self.maxBytes <= 0:
            return False

        if self.stream is None:
            self.stream = self._open()

        message = self.format(record) + self.terminator
        return self._current_file_size() + self._encoded_message_size(message) >= self.maxBytes

    def emit(self, record):
        message = self.format(record) + self.terminator

        self._ensure_process_lock()
        fcntl.flock(self._lock_fd, fcntl.LOCK_EX)
        try:
            # Reopen under the process lock: another process may have
            # rotated the file since this handler last wrote to it.
            self._close_stream()
            self.stream = self._open()

            if (
                self.maxBytes > 0
                and self._current_file_size() + self._encoded_message_size(message) >= self.maxBytes
            ):
                self._close_stream()
                self._rotate_locked()
                self.stream = self._open()

            self.stream.write(message)
            self.stream.flush()
        finally:
            fcntl.flock(self._lock_fd, fcntl.LOCK_UN)

    def doRollover(self):
        self._ensure_process_lock()
        fcntl.flock(self._lock_fd, fcntl.LOCK_EX)
        try:
            self._close_stream()
            self._rotate_locked()
            self.stream = self._open()
        finally:
            fcntl.flock(self._lock_fd, fcntl.LOCK_UN)

    def close(self):
        try:
            self._close_stream()
        finally:
            if self._lock_fd >= 0:
                os.close(self._lock_fd)
                self._lock_fd = -1

            if self._directory_fd >= 0:
                os.close(self._directory_fd)
                self._directory_fd = -1

            super().close()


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
