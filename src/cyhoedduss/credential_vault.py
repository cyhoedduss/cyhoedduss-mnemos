import base64
import fcntl
import json
import os
import re
import stat
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from .errors import CredentialError


class CredentialVault:
    """Encrypted local storage for provider credentials."""

    VERSION = 1
    SALT_SIZE = 16
    MAX_FILE_SIZE = 1_000_000
    MAX_PLAINTEXT_SIZE = 700_000
    MAX_CREDENTIAL_SIZE = 8192
    MAX_PROVIDERS = 128
    MAX_PASSPHRASE_SIZE = 1024

    def __init__(self, path, passphrase):
        self.path = Path(path)
        self.lock_path = self.path.with_name(
            self.path.name + ".lock"
        )

        if (
            not isinstance(passphrase, str)
            or not 12 <= len(passphrase) <= self.MAX_PASSPHRASE_SIZE
            or "\x00" in passphrase
        ):
            raise CredentialError("Invalid passphrase.")

        try:
            self._passphrase = passphrase.encode("utf-8")
        except UnicodeEncodeError:
            raise CredentialError("Invalid passphrase.") from None

        try:
            self.path.parent.mkdir(
                parents=True, exist_ok=True, mode=0o700
            )
            os.chmod(self.path.parent, 0o700)
        except OSError:
            raise CredentialError(
                "Unable to secure vault directory."
            ) from None

        with self._locked():
            if self.path.is_symlink():
                raise CredentialError(
                    "Vault path must not be a symbolic link."
                )

            if self.path.exists():
                self._load(self._passphrase)
            else:
                self._salt = os.urandom(self.SALT_SIZE)
                self._fernet = self._derive_fernet(
                    self._passphrase, self._salt
                )
                self._credentials = {}
                self._save(self._credentials)

    @contextmanager
    def _locked(self):
        """Acquire an exclusive process-level vault lock."""
        descriptor = None
        locked = False

        try:
            try:
                nofollow = getattr(os, "O_NOFOLLOW", None)
                if nofollow is None:
                    raise CredentialError(
                        "Secure lock-file opening is unavailable."
                    )

                flags = os.O_CREAT | os.O_RDWR | nofollow

                descriptor = os.open(
                    self.lock_path, flags, 0o600
                )

                info = os.fstat(descriptor)

                if not stat.S_ISREG(info.st_mode):
                    raise CredentialError(
                        "Vault lock must be a regular file."
                    )

                os.fchmod(descriptor, 0o600)
                fcntl.flock(descriptor, fcntl.LOCK_EX)
                locked = True

            except CredentialError:
                raise
            except OSError:
                raise CredentialError(
                    "Unable to acquire vault lock."
                ) from None

            yield

        finally:
            if descriptor is not None:
                active_error = sys.exc_info()[0] is not None
                cleanup_error = False

                try:
                    if locked:
                        fcntl.flock(
                            descriptor, fcntl.LOCK_UN
                        )
                except OSError:
                    cleanup_error = True
                finally:
                    try:
                        os.close(descriptor)
                    except OSError:
                        cleanup_error = True

                if cleanup_error and not active_error:
                    raise CredentialError(
                        "Unable to release vault lock."
                    ) from None

    @staticmethod
    def _derive_fernet(passphrase, salt):
        kdf = Scrypt(
            salt=salt,
            length=32,
            n=2**14,
            r=8,
            p=1,
        )
        key = base64.urlsafe_b64encode(kdf.derive(passphrase))
        return Fernet(key)

    @staticmethod
    def _reject_duplicate_keys(pairs):
        result = {}

        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key.")
            result[key] = value

        return result

    @classmethod
    def _decode_json(cls, content):
        return json.loads(
            content,
            object_pairs_hook=cls._reject_duplicate_keys,
        )

    @staticmethod
    def _normalize_provider(provider_id):
        if not isinstance(provider_id, str):
            raise CredentialError("Invalid provider identifier.")

        provider_id = provider_id.strip().lower()

        if not re.fullmatch(r"[a-z0-9_.-]{1,64}", provider_id):
            raise CredentialError("Invalid provider identifier.")

        return provider_id

    def _load(self, passphrase):
        descriptor = None

        try:
            flags = os.O_RDONLY
            flags |= getattr(os, "O_NOFOLLOW", 0)

            descriptor = os.open(self.path, flags)
            file_info = os.fstat(descriptor)

            if not stat.S_ISREG(file_info.st_mode):
                raise CredentialError(
                    "Vault path must be a regular file."
                )

            if file_info.st_size > self.MAX_FILE_SIZE:
                raise CredentialError(
                    "Vault file exceeds allowed size."
                )

            os.fchmod(descriptor, 0o600)

            with os.fdopen(descriptor, "rb") as file:
                descriptor = None
                content = file.read(self.MAX_FILE_SIZE + 1)

            if len(content) > self.MAX_FILE_SIZE:
                raise CredentialError(
                    "Vault file exceeds allowed size."
                )

            raw = self._decode_json(content.decode("utf-8"))

            if not isinstance(raw, dict) or set(raw) != {
                "version", "salt", "ciphertext"
            }:
                raise CredentialError("Invalid vault file format.")

            if (
                type(raw["version"]) is not int
                or raw["version"] != self.VERSION
            ):
                raise CredentialError(
                    "Unsupported vault file version."
                )

            if (
                not isinstance(raw["salt"], str)
                or not re.fullmatch(r"[0-9a-fA-F]{32}", raw["salt"])
            ):
                raise CredentialError("Invalid vault salt.")

            salt = bytes.fromhex(raw["salt"])

            if (
                not isinstance(raw["ciphertext"], str)
                or not raw["ciphertext"]
            ):
                raise CredentialError("Invalid vault ciphertext.")

            fernet = self._derive_fernet(passphrase, salt)
            plaintext = fernet.decrypt(
                raw["ciphertext"].encode("ascii")
            )

            if len(plaintext) > self.MAX_PLAINTEXT_SIZE:
                raise CredentialError(
                    "Vault contents exceed allowed size."
                )

            credentials = self._decode_json(
                plaintext.decode("utf-8")
            )

            if (
                not isinstance(credentials, dict)
                or len(credentials) > self.MAX_PROVIDERS
            ):
                raise CredentialError("Invalid vault contents.")

            validated = {}

            for provider, credential in credentials.items():
                normalized = self._normalize_provider(provider)

                if normalized in validated:
                    raise CredentialError(
                        "Duplicate provider identifier."
                    )

                if (
                    not isinstance(credential, str)
                    or not credential
                    or len(credential) > self.MAX_CREDENTIAL_SIZE
                    or "\x00" in credential
                ):
                    raise CredentialError(
                        "Invalid stored credential."
                    )

                validated[normalized] = credential

            self._salt = salt
            self._fernet = fernet
            self._credentials = validated

        except CredentialError:
            raise
        except InvalidToken:
            raise CredentialError(
                "Vault authentication failed."
            ) from None
        except (OSError, ValueError, TypeError, UnicodeError, KeyError, RecursionError):
            raise CredentialError(
                "Unable to read credential vault."
            ) from None
        finally:
            if descriptor is not None:
                active_error = sys.exc_info()[0] is not None
                try:
                    os.close(descriptor)
                except OSError:
                    if not active_error:
                        raise CredentialError(
                            "Unable to close credential vault."
                        ) from None

    def _save(self, credentials):
        temporary_path = None

        try:
            plaintext = json.dumps(
                credentials,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")

            if len(plaintext) > self.MAX_PLAINTEXT_SIZE:
                raise CredentialError(
                    "Vault contents exceed allowed size."
                )

            ciphertext = self._fernet.encrypt(
                plaintext
            ).decode("ascii")

            envelope = {
                "version": self.VERSION,
                "salt": self._salt.hex(),
                "ciphertext": ciphertext,
            }

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=".vault-",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
                os.fchmod(temporary.fileno(), 0o600)
                json.dump(envelope, temporary)
                temporary.write("\n")
                temporary.flush()
                os.fsync(temporary.fileno())

            os.replace(temporary_path, self.path)
            temporary_path = None

            directory_fd = os.open(
                self.path.parent,
                os.O_RDONLY | getattr(os, "O_DIRECTORY", 0),
            )
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)

        except CredentialError:
            raise
        except (OSError, ValueError, TypeError, RecursionError):
            raise CredentialError(
                "Unable to save credential vault. "
                "The update may have been committed; reopen the vault."
            ) from None
        finally:
            if temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def set(self, provider_id, credential):
        provider = self._normalize_provider(provider_id)

        if (
            not isinstance(credential, str)
            or not credential
            or len(credential) > self.MAX_CREDENTIAL_SIZE
            or "\x00" in credential
        ):
            raise CredentialError("Invalid credential value.")

        with self._locked():
            self._load(self._passphrase)

            if (
                provider not in self._credentials
                and len(self._credentials) >= self.MAX_PROVIDERS
            ):
                raise CredentialError(
                    "Maximum number of providers reached."
                )

            updated = self._credentials.copy()
            updated[provider] = credential

            self._save(updated)
            self._credentials = updated

        return provider

    def get(self, provider_id):
        provider = self._normalize_provider(provider_id)

        with self._locked():
            self._load(self._passphrase)
            return self._credentials.get(provider)

    def delete(self, provider_id):
        provider = self._normalize_provider(provider_id)

        with self._locked():
            self._load(self._passphrase)

            if provider not in self._credentials:
                return False

            updated = self._credentials.copy()
            del updated[provider]

            self._save(updated)
            self._credentials = updated

        return True

    def list_providers(self):
        with self._locked():
            self._load(self._passphrase)
            return sorted(self._credentials)
