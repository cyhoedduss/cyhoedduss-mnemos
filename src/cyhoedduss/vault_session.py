"""Lifecycle management for the encrypted credential vault."""

from enum import Enum
from pathlib import Path

from cyhoedduss.credential_vault import CredentialVault
from cyhoedduss.errors import CredentialError


class VaultState(str, Enum):
    LOCKED = "LOCKED"
    UNLOCKED = "UNLOCKED"
    CLOSED = "CLOSED"


class VaultSessionManager:
    """Own one vault instance for the lifetime of an application session."""

    def __init__(self, path=None):
        if path is None:
            path = (
                Path.home()
                / ".local"
                / "share"
                / "cyhoedduss"
                / "vault.json"
            )
        self.path = Path(path)
        self._vault = None
        self._state = VaultState.LOCKED

    @property
    def state(self):
        return self._state

    @property
    def is_unlocked(self):
        return self._state is VaultState.UNLOCKED

    @property
    def vault(self):
        if not self.is_unlocked or self._vault is None:
            raise CredentialError("Vault is locked.")
        return self._vault

    def initialize(self, passphrase, confirmation):
        """Explicitly create a new vault; never overwrite an existing one."""
        if self._state is VaultState.CLOSED:
            raise CredentialError("Vault session is closed.")
        if self._state is VaultState.UNLOCKED:
            raise CredentialError("Vault is already unlocked.")
        if passphrase != confirmation:
            raise CredentialError("Passphrase confirmation does not match.")

        vault = CredentialVault(
            self.path,
            passphrase,
            create_if_missing=True,
            create_only=True,
        )
        self._vault = vault
        self._state = VaultState.UNLOCKED
        return True

    def unlock(self, passphrase):
        """Open an existing vault only; a missing file is never created."""
        if self._state is VaultState.CLOSED:
            raise CredentialError("Vault session is closed.")
        if self._state is VaultState.UNLOCKED:
            raise CredentialError("Vault is already unlocked.")

        vault = CredentialVault(
            self.path,
            passphrase,
            create_if_missing=False,
        )
        self._vault = vault
        self._state = VaultState.UNLOCKED
        return True

    def verify_passphrase(self, passphrase):
        """Re-authenticate without replacing the active vault instance."""
        if self._state is VaultState.CLOSED:
            raise CredentialError("Vault session is closed.")

        temporary = CredentialVault(
            self.path,
            passphrase,
            create_if_missing=False,
        )
        try:
            return True
        finally:
            temporary.close()

    def lock(self):
        """Close the active vault and return the session to LOCKED."""
        if self._state is VaultState.CLOSED:
            return False
        if self._vault is not None:
            self._vault.close()
            self._vault = None
        self._state = VaultState.LOCKED
        return True

    def close(self):
        """Permanently close this manager instance."""
        if self._state is VaultState.CLOSED:
            return False
        if self._vault is not None:
            self._vault.close()
            self._vault = None
        self._state = VaultState.CLOSED
        return True

    def status(self):
        """Return session state without exposing vault filesystem details."""
        return {"state": self._state.value}

    def derive_history_fernet(self, salt):
        """Derive the HISTORY key only while the Vault is unlocked."""
        return self.vault.derive_history_fernet(salt)

    def derive_smart_memory_fernet(self, salt):
        """Derive the Smart Memory key only while the Vault is unlocked."""
        return self.vault.derive_smart_memory_fernet(salt)

    def set(self, provider_id, credential):
        return self.vault.set(provider_id, credential)

    def set_deepseek_web_token(self, token):
        return self.vault.set_deepseek_web_token(token)

    def get_deepseek_web_token(self):
        return self.vault.get_deepseek_web_token()

    def set_cloudflare_credentials(self, account_id, api_token):
        return self.vault.set_cloudflare_credentials(
            account_id, api_token
        )

    def get_cloudflare_credentials(self):
        return self.vault.get_cloudflare_credentials()

    def get(self, provider_id):
        return self.vault.get(provider_id)

    def delete(self, provider_id):
        return self.vault.delete(provider_id)

    def list_providers(self):
        return self.vault.list_providers()
