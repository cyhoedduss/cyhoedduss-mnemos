import base64
import fcntl
import json
import os
import re
import secrets
import stat
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from .errors import CredentialError


def _open_vault_directory(directory, create=False):
    """Open a private vault directory without following symlinks."""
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
        raise OSError("Vault directory is outside approved storage roots.")

    _, anchor, relative = max(matches, key=lambda item: item[0])

    required = ("O_DIRECTORY", "O_NOFOLLOW")
    if any(not hasattr(os, name) for name in required):
        raise OSError("Secure directory opening is unavailable.")

    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    flags |= getattr(os, "O_CLOEXEC", 0)
    directory_fd = os.open(anchor, flags)

    try:
        anchor_info = os.fstat(directory_fd)
        if not stat.S_ISDIR(anchor_info.st_mode):
            raise OSError("Vault anchor must be a directory.")

        if not relative.parts:
            if anchor_info.st_uid != os.geteuid():
                raise OSError("Vault directory has an unexpected owner.")
            if stat.S_IMODE(anchor_info.st_mode) & 0o077:
                raise OSError("Vault anchor is not private.")
            result = directory_fd
            directory_fd = -1
            return result

        for index, component in enumerate(relative.parts):
            if component in ("", ".", ".."):
                raise OSError("Invalid vault directory component.")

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

            info = os.fstat(next_fd)
            if not stat.S_ISDIR(info.st_mode):
                os.close(next_fd)
                raise OSError("Vault path component is not a directory.")

            is_final = index == len(relative.parts) - 1
            if is_final:
                if info.st_uid != os.geteuid():
                    os.close(next_fd)
                    raise OSError("Vault directory has an unexpected owner.")
                os.fchmod(next_fd, 0o700)
            elif stat.S_IMODE(info.st_mode) & 0o022:
                os.close(next_fd)
                raise OSError("Vault parent directory permissions are too broad.")

            os.close(directory_fd)
            directory_fd = next_fd

        result = directory_fd
        directory_fd = -1
        return result
    finally:
        if directory_fd >= 0:
            os.close(directory_fd)


class CredentialVault:
    """Encrypted local storage for provider credentials."""

    VERSION = 1
    SALT_SIZE = 16
    MAX_FILE_SIZE = 1_000_000
    MAX_PLAINTEXT_SIZE = 700_000
    MAX_CREDENTIAL_SIZE = 8192
    MAX_PROVIDERS = 128
    MAX_PASSPHRASE_SIZE = 1024

    def __init__(
        self, path, passphrase, *,
        create_if_missing=True, create_only=False,
    ):
        self._closed = False
        self.path = Path(os.path.abspath(path))
        self.lock_path = self.path.with_name(
            self.path.name + ".lock"
        )

        if (
            not isinstance(create_if_missing, bool)
            or not isinstance(create_only, bool)
            or (create_only and not create_if_missing)
        ):
            raise CredentialError("Invalid vault creation mode.")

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
            with self._locked() as directory_fd:
                try:
                    os.stat(
                        self.path.name,
                        dir_fd=directory_fd,
                        follow_symlinks=False,
                    )
                except FileNotFoundError:
                    if not create_if_missing:
                        raise CredentialError("Vault does not exist.")
                    self._salt = os.urandom(self.SALT_SIZE)
                    self._fernet = self._derive_fernet(
                        self._passphrase, self._salt
                    )
                    self._credentials = {}
                    self._save(self._credentials, directory_fd)
                else:
                    if create_only:
                        raise CredentialError("Vault already exists.")
                    self._load(self._passphrase, directory_fd)
        except CredentialError:
            raise
        except OSError:
            raise CredentialError(
                "Unable to secure vault directory."
            ) from None

    @contextmanager
    def _locked(self):
        """Acquire an exclusive process-level lock relative to a safe directory."""
        directory_fd = None
        descriptor = None
        locked = False

        try:
            try:
                directory_fd = _open_vault_directory(
                    self.path.parent,
                    create=True,
                )

                if not hasattr(os, "O_NOFOLLOW"):
                    raise CredentialError(
                        "Secure lock-file opening is unavailable."
                    )

                flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW
                flags |= getattr(os, "O_CLOEXEC", 0)
                descriptor = os.open(
                    self.lock_path.name,
                    flags,
                    0o600,
                    dir_fd=directory_fd,
                )

                info = os.fstat(descriptor)
                if not stat.S_ISREG(info.st_mode):
                    raise CredentialError(
                        "Vault lock must be a regular file."
                    )
                if info.st_uid != os.geteuid():
                    raise CredentialError(
                        "Vault lock has an unexpected owner."
                    )
                if info.st_nlink != 1:
                    raise CredentialError(
                        "Vault lock must not have hard links."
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

            yield directory_fd

        finally:
            active_error = sys.exc_info()[0] is not None
            cleanup_error = False

            if descriptor is not None:
                try:
                    if locked:
                        fcntl.flock(descriptor, fcntl.LOCK_UN)
                except OSError:
                    cleanup_error = True
                finally:
                    try:
                        os.close(descriptor)
                    except OSError:
                        cleanup_error = True

            if directory_fd is not None:
                try:
                    os.close(directory_fd)
                except OSError:
                    cleanup_error = True

            if cleanup_error and not active_error:
                raise CredentialError(
                    "Unable to release vault lock."
                ) from None

    def derive_history_fernet(self, salt):
        """Derive a separate HISTORY key from the active Vault passphrase."""
        self._ensure_open()
        if not isinstance(salt, bytes) or len(salt) != self.SALT_SIZE:
            raise CredentialError("Invalid HISTORY encryption salt.")
        return self._derive_fernet(self._passphrase, salt)

    def derive_smart_memory_fernet(self, salt):
        """Derive an independent Smart Memory key from the Vault passphrase."""
        self._ensure_open()
        if not isinstance(salt, bytes) or len(salt) != self.SALT_SIZE:
            raise CredentialError("Invalid Smart Memory encryption salt.")
        return self._derive_fernet(self._passphrase, salt)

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

    def _load(self, passphrase, directory_fd):
        descriptor = None

        try:
            if not hasattr(os, "O_NOFOLLOW"):
                raise CredentialError("Secure vault opening is unavailable.")
            flags = os.O_RDONLY | os.O_NOFOLLOW
            flags |= getattr(os, "O_CLOEXEC", 0)

            descriptor = os.open(
                self.path.name, flags, dir_fd=directory_fd
            )
            file_info = os.fstat(descriptor)

            if not stat.S_ISREG(file_info.st_mode):
                raise CredentialError(
                    "Vault path must be a regular file."
                )

            if file_info.st_uid != os.geteuid():
                raise CredentialError(
                    "Vault file has an unexpected owner."
                )

            if file_info.st_nlink != 1:
                raise CredentialError(
                    "Vault file must not have hard links."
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

            cached_salt = getattr(self, "_salt", None)
            cached_fernet = getattr(self, "_fernet", None)
            if (
                cached_fernet is not None
                and cached_salt == salt
                and passphrase == self._passphrase
            ):
                fernet = cached_fernet
            else:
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

                if normalized == "cloudflare":
                    validated[normalized] = (
                        self._validate_cloudflare_credentials(credential)
                    )
                else:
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

    def _save(self, credentials, directory_fd):
        temporary_name = None
        descriptor = None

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
            content = (
                json.dumps(envelope, separators=(",", ":")) + "\n"
            ).encode("utf-8")

            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            flags |= os.O_NOFOLLOW
            flags |= getattr(os, "O_CLOEXEC", 0)

            for _ in range(10):
                candidate = f".vault-{secrets.token_hex(12)}.tmp"
                try:
                    descriptor = os.open(
                        candidate,
                        flags,
                        0o600,
                        dir_fd=directory_fd,
                    )
                    temporary_name = candidate
                    break
                except FileExistsError:
                    continue
            else:
                raise OSError("Unable to allocate a unique vault temporary file.")

            temporary = os.fdopen(descriptor, "wb")
            descriptor = None

            with temporary:
                os.fchmod(temporary.fileno(), 0o600)
                temporary.write(content)
                temporary.flush()
                os.fsync(temporary.fileno())

            # POSIX rename within one directory atomically replaces the target.
            os.rename(
                temporary_name,
                self.path.name,
                src_dir_fd=directory_fd,
                dst_dir_fd=directory_fd,
            )
            temporary_name = None
            os.fsync(directory_fd)

        except CredentialError:
            raise
        except (OSError, ValueError, TypeError, RecursionError):
            raise CredentialError(
                "Unable to save credential vault. "
                "The update may have been committed; reopen the vault."
            ) from None
        finally:
            if descriptor is not None:
                try:
                    os.close(descriptor)
                except OSError:
                    pass

            if temporary_name is not None:
                try:
                    os.unlink(temporary_name, dir_fd=directory_fd)
                except OSError:
                    pass

    @classmethod
    def _validate_cloudflare_credentials(cls, credentials):
        if (
            not isinstance(credentials, dict)
            or set(credentials) != {"account_id", "api_token"}
        ):
            raise CredentialError(
                "Invalid Cloudflare credential structure."
            )

        account_id = credentials["account_id"]
        api_token = credentials["api_token"]

        if (
            not isinstance(account_id, str)
            or not re.fullmatch(r"[0-9a-fA-F]{32}", account_id)
        ):
            raise CredentialError("Invalid Cloudflare Account ID.")

        if (
            not isinstance(api_token, str)
            or not api_token.strip()
            or len(api_token) > cls.MAX_CREDENTIAL_SIZE
            or "\x00" in api_token
        ):
            raise CredentialError("Invalid Cloudflare API Token.")

        return {
            "account_id": account_id.lower(),
            "api_token": api_token,
        }

    def set_deepseek_web_token(self, token):
        self._ensure_open()

        if (
            not isinstance(token, str)
            or not token
            or len(token) > self.MAX_CREDENTIAL_SIZE
            or "\x00" in token
        ):
            raise CredentialError("Invalid DeepSeek Web token.")

        with self._locked() as directory_fd:
            self._load(self._passphrase, directory_fd)

            if (
                "deepseek_web" not in self._credentials
                and len(self._credentials) >= self.MAX_PROVIDERS
            ):
                raise CredentialError(
                    "Maximum number of providers reached."
                )

            updated = self._credentials.copy()
            updated["deepseek_web"] = token
            self._save(updated, directory_fd)
            self._credentials = updated

        return "deepseek_web"

    def get_deepseek_web_token(self):
        token = self.get("deepseek_web")
        return token if isinstance(token, str) and token else None

    def set(self, provider_id, credential):
        self._ensure_open()
        provider = self._normalize_provider(provider_id)

        if provider == "cloudflare":
            raise CredentialError(
                "Use set_cloudflare_credentials for Cloudflare."
            )
        if provider == "deepseek_web":
            raise CredentialError(
                "Use set_deepseek_web_token for DeepSeek Web."
            )

        if (
            not isinstance(credential, str)
            or not credential
            or len(credential) > self.MAX_CREDENTIAL_SIZE
            or "\x00" in credential
        ):
            raise CredentialError("Invalid credential value.")

        with self._locked() as directory_fd:
            self._load(self._passphrase, directory_fd)

            if (
                provider not in self._credentials
                and len(self._credentials) >= self.MAX_PROVIDERS
            ):
                raise CredentialError(
                    "Maximum number of providers reached."
                )

            updated = self._credentials.copy()
            updated[provider] = credential

            self._save(updated, directory_fd)
            self._credentials = updated

        return provider

    def set_cloudflare_credentials(self, account_id, api_token):
        self._ensure_open()
        credentials = self._validate_cloudflare_credentials({
            "account_id": account_id,
            "api_token": api_token,
        })

        with self._locked() as directory_fd:
            self._load(self._passphrase, directory_fd)

            if (
                "cloudflare" not in self._credentials
                and len(self._credentials) >= self.MAX_PROVIDERS
            ):
                raise CredentialError(
                    "Maximum number of providers reached."
                )

            updated = self._credentials.copy()
            updated["cloudflare"] = credentials
            self._save(updated, directory_fd)
            self._credentials = updated

        return "cloudflare"

    def get_cloudflare_credentials(self):
        credentials = self.get("cloudflare")
        if credentials is None:
            return None
        return dict(credentials)

    def get(self, provider_id):
        self._ensure_open()
        provider = self._normalize_provider(provider_id)

        with self._locked() as directory_fd:
            self._load(self._passphrase, directory_fd)
            credential = self._credentials.get(provider)
            if provider == "cloudflare" and credential is not None:
                return dict(credential)
            return credential

    def delete(self, provider_id):
        self._ensure_open()
        provider = self._normalize_provider(provider_id)

        with self._locked() as directory_fd:
            self._load(self._passphrase, directory_fd)

            if provider not in self._credentials:
                return False

            updated = self._credentials.copy()
            del updated[provider]

            self._save(updated, directory_fd)
            self._credentials = updated

        return True

    def list_providers(self):
        self._ensure_open()
        with self._locked() as directory_fd:
            self._load(self._passphrase, directory_fd)
            return sorted(self._credentials)

    def _ensure_open(self):
        if self._closed:
            raise CredentialError("Credential vault is closed.")

    def close(self):
        """Close the vault and clear retained secret references."""
        if self._closed:
            return

        self._credentials.clear()
        self._credentials = {}
        self._fernet = None
        self._salt = None
        self._passphrase = None
        self._closed = True
