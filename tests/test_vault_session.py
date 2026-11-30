import pytest

from cyhoedduss.errors import CredentialError
from cyhoedduss.vault_session import VaultSessionManager, VaultState


PASSPHRASE = "correct-horse-battery-staple"


def test_session_starts_locked_without_creating_vault(tmp_path):
    path = tmp_path / "vault.json"
    manager = VaultSessionManager(path)

    assert manager.state is VaultState.LOCKED
    assert manager.status() == {"state": "LOCKED"}
    assert not path.exists()


def test_unlock_missing_vault_does_not_create_file(tmp_path):
    path = tmp_path / "vault.json"
    manager = VaultSessionManager(path)

    with pytest.raises(CredentialError):
        manager.unlock(PASSPHRASE)

    assert not path.exists()
    assert manager.state is VaultState.LOCKED


def test_initialize_requires_matching_confirmation(tmp_path):
    path = tmp_path / "vault.json"
    manager = VaultSessionManager(path)

    with pytest.raises(CredentialError):
        manager.initialize(PASSPHRASE, "different-passphrase")

    assert not path.exists()


def test_initialize_creates_vault_and_unlocks_session(tmp_path):
    path = tmp_path / "vault.json"
    manager = VaultSessionManager(path)

    assert manager.initialize(PASSPHRASE, PASSPHRASE) is True
    assert manager.state is VaultState.UNLOCKED
    assert path.is_file()


def test_initialize_never_overwrites_existing_vault(tmp_path):
    path = tmp_path / "vault.json"
    first = VaultSessionManager(path)
    first.initialize(PASSPHRASE, PASSPHRASE)
    first.set("example", "fake-key")
    first.close()

    second = VaultSessionManager(path)
    with pytest.raises(CredentialError):
        second.initialize(PASSPHRASE, PASSPHRASE)

    check = VaultSessionManager(path)
    check.unlock(PASSPHRASE)
    assert check.get("example") == "fake-key"


def test_unlock_existing_vault_and_access_credentials(tmp_path):
    path = tmp_path / "vault.json"
    creator = VaultSessionManager(path)
    creator.initialize(PASSPHRASE, PASSPHRASE)
    creator.set("example", "fake-key")
    creator.close()

    manager = VaultSessionManager(path)
    assert manager.unlock(PASSPHRASE) is True
    assert manager.get("example") == "fake-key"


def test_wrong_passphrase_does_not_unlock(tmp_path):
    path = tmp_path / "vault.json"
    creator = VaultSessionManager(path)
    creator.initialize(PASSPHRASE, PASSPHRASE)
    creator.close()

    manager = VaultSessionManager(path)
    with pytest.raises(CredentialError):
        manager.unlock("incorrect-passphrase")

    assert manager.state is VaultState.LOCKED


def test_verify_passphrase_does_not_replace_active_vault(tmp_path):
    path = tmp_path / "vault.json"
    manager = VaultSessionManager(path)
    manager.initialize(PASSPHRASE, PASSPHRASE)
    active = manager.vault

    assert manager.verify_passphrase(PASSPHRASE) is True
    assert manager.vault is active

    with pytest.raises(CredentialError):
        manager.verify_passphrase("incorrect-passphrase")


def test_lock_closes_vault_and_can_unlock_again(tmp_path):
    path = tmp_path / "vault.json"
    manager = VaultSessionManager(path)
    manager.initialize(PASSPHRASE, PASSPHRASE)
    active = manager.vault

    assert manager.lock() is True
    assert manager.state is VaultState.LOCKED
    assert active._closed is True

    with pytest.raises(CredentialError):
        manager.get("example")

    manager.unlock(PASSPHRASE)
    assert manager.state is VaultState.UNLOCKED


def test_close_is_final_and_idempotent(tmp_path):
    path = tmp_path / "vault.json"
    manager = VaultSessionManager(path)
    manager.initialize(PASSPHRASE, PASSPHRASE)
    active = manager.vault

    assert manager.close() is True
    assert manager.close() is False
    assert active._closed is True
    assert manager.state is VaultState.CLOSED

    with pytest.raises(CredentialError):
        manager.unlock(PASSPHRASE)

    with pytest.raises(CredentialError):
        manager.initialize(PASSPHRASE, PASSPHRASE)


def test_locked_session_rejects_credential_access(tmp_path):
    manager = VaultSessionManager(tmp_path / "vault.json")

    with pytest.raises(CredentialError):
        manager.get("example")

    with pytest.raises(CredentialError):
        manager.set("example", "fake-key")


def test_cloudflare_credentials_session_round_trip(tmp_path):
    path = tmp_path / "vault.json"
    manager = VaultSessionManager(path)
    manager.initialize(PASSPHRASE, PASSPHRASE)

    account_id = "c" * 32
    api_token = "fake-cloudflare-session-token"
    manager.set_cloudflare_credentials(account_id, api_token)

    assert manager.get_cloudflare_credentials() == {
        "account_id": account_id,
        "api_token": api_token,
    }

    manager.close()

    reopened = VaultSessionManager(path)
    reopened.unlock(PASSPHRASE)
    assert reopened.get_cloudflare_credentials() == {
        "account_id": account_id,
        "api_token": api_token,
    }
