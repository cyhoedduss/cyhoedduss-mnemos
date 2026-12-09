import json
import os
import stat

import pytest

from cyhoedduss.credential_vault import CredentialVault
from cyhoedduss.errors import CredentialError


PASSPHRASE = "correct-horse-battery-staple"


def test_store_and_retrieve_credential(tmp_path):
    path = tmp_path / "vault.json"
    vault = CredentialVault(path, PASSPHRASE)

    vault.set("Example", "fake-test-key-123")

    reopened = CredentialVault(path, PASSPHRASE)
    assert reopened.get("example") == "fake-test-key-123"


def test_credential_is_not_stored_as_plaintext(tmp_path):
    path = tmp_path / "vault.json"
    secret = "fake-secret-for-encryption-test"

    vault = CredentialVault(path, PASSPHRASE)
    vault.set("example", secret)

    assert secret not in path.read_text(encoding="utf-8")


def test_vault_file_has_restricted_permissions(tmp_path):
    path = tmp_path / "vault.json"
    CredentialVault(path, PASSPHRASE)

    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_wrong_passphrase_is_rejected(tmp_path):
    path = tmp_path / "vault.json"
    CredentialVault(path, PASSPHRASE)

    with pytest.raises(CredentialError):
        CredentialVault(path, "incorrect-passphrase")


def test_invalid_short_passphrase_is_rejected(tmp_path):
    with pytest.raises(CredentialError):
        CredentialVault(tmp_path / "vault.json", "short")


def test_provider_identifier_is_normalized(tmp_path):
    vault = CredentialVault(tmp_path / "vault.json", PASSPHRASE)
    vault.set("  Example  ", "fake-key")

    assert vault.list_providers() == ["example"]


def test_invalid_provider_identifier_is_rejected(tmp_path):
    vault = CredentialVault(tmp_path / "vault.json", PASSPHRASE)

    with pytest.raises(CredentialError):
        vault.set("../example", "fake-key")


def test_invalid_credential_is_rejected(tmp_path):
    vault = CredentialVault(tmp_path / "vault.json", PASSPHRASE)

    with pytest.raises(CredentialError):
        vault.set("example", "")


def test_delete_credential(tmp_path):
    vault = CredentialVault(tmp_path / "vault.json", PASSPHRASE)
    vault.set("example", "fake-key")

    assert vault.delete("example") is True
    assert vault.get("example") is None
    assert vault.delete("example") is False


def test_tampered_vault_is_rejected(tmp_path):
    path = tmp_path / "vault.json"
    CredentialVault(path, PASSPHRASE)

    data = json.loads(path.read_text(encoding="utf-8"))
    data["ciphertext"] = "tampered-data"
    path.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(CredentialError):
        CredentialVault(path, PASSPHRASE)


def test_symlink_vault_path_is_rejected(tmp_path):
    original = tmp_path / "original.json"
    link = tmp_path / "link.json"
    CredentialVault(original, PASSPHRASE)
    os.symlink(original, link)

    with pytest.raises(CredentialError):
        CredentialVault(link, PASSPHRASE)


def test_failed_update_preserves_existing_credential(tmp_path):
    vault = CredentialVault(tmp_path / "vault.json", PASSPHRASE)
    vault.set("example", "original-fake-key")

    with pytest.raises(CredentialError):
        vault.set("example", "")

    assert vault.get("example") == "original-fake-key"


def test_boolean_vault_version_is_rejected(tmp_path):
    import json
    import pytest

    from cyhoedduss.credential_vault import CredentialVault
    from cyhoedduss.errors import CredentialError

    path = tmp_path / "vault.json"
    CredentialVault(path, "correct-horse-battery-staple")

    envelope = json.loads(path.read_text())
    envelope["version"] = True
    path.write_text(json.dumps(envelope))

    with pytest.raises(CredentialError):
        CredentialVault(path, "correct-horse-battery-staple")


def test_existing_vault_permissions_are_restricted(tmp_path):
    import os
    import stat

    from cyhoedduss.credential_vault import CredentialVault

    path = tmp_path / "vault.json"
    CredentialVault(path, "correct-horse-battery-staple")

    os.chmod(path, 0o644)
    CredentialVault(path, "correct-horse-battery-staple")

    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_vault_directory_permissions_are_restricted(tmp_path):
    import os
    import stat

    from cyhoedduss.credential_vault import CredentialVault

    directory = tmp_path / "private-vault"
    directory.mkdir()
    os.chmod(directory, 0o755)

    CredentialVault(
        directory / "vault.json",
        "correct-horse-battery-staple",
    )

    assert stat.S_IMODE(directory.stat().st_mode) == 0o700


def test_separate_vault_instances_do_not_overwrite_updates(tmp_path):
    path = tmp_path / "vault.json"

    first = CredentialVault(path, PASSPHRASE)
    second = CredentialVault(path, PASSPHRASE)

    first.set("provider_a", "fake-key-a")
    second.set("provider_b", "fake-key-b")

    reopened = CredentialVault(path, PASSPHRASE)

    assert reopened.get("provider_a") == "fake-key-a"
    assert reopened.get("provider_b") == "fake-key-b"


def test_concurrent_writes_preserve_all_credentials(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    path = tmp_path / "vault.json"

    vaults = [
        CredentialVault(path, PASSPHRASE)
        for _ in range(8)
    ]

    def save_credential(index):
        vaults[index].set(
            f"provider_{index}",
            f"fake-key-{index}",
        )

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(save_credential, range(8)))

    reopened = CredentialVault(path, PASSPHRASE)

    for index in range(8):
        assert reopened.get(f"provider_{index}") == f"fake-key-{index}"


def test_vault_lock_symlink_is_rejected(tmp_path):
    path = tmp_path / "vault.json"
    CredentialVault(path, PASSPHRASE)

    lock_path = path.with_name(path.name + ".lock")
    lock_path.unlink()

    target = tmp_path / "other-lock"
    target.write_text("not a vault lock")

    os.symlink(target, lock_path)

    with pytest.raises(CredentialError):
        CredentialVault(path, PASSPHRASE)


def test_failed_replace_preserves_existing_vault(
    tmp_path, monkeypatch
):
    import cyhoedduss.credential_vault as vault_module

    path = tmp_path / "vault.json"
    vault = CredentialVault(path, PASSPHRASE)
    vault.set("example", "original-fake-key")

    original_rename = vault_module.os.rename

    def failing_rename(source, destination, **kwargs):
        raise OSError("Simulated replacement failure")

    monkeypatch.setattr(
        vault_module.os, "rename", failing_rename
    )

    with pytest.raises(CredentialError):
        vault.set("example", "replacement-fake-key")

    monkeypatch.setattr(
        vault_module.os, "rename", original_rename
    )

    reopened = CredentialVault(path, PASSPHRASE)
    assert reopened.get("example") == "original-fake-key"


def test_failed_replace_cleans_temporary_file(
    tmp_path, monkeypatch
):
    import cyhoedduss.credential_vault as vault_module

    path = tmp_path / "vault.json"
    vault = CredentialVault(path, PASSPHRASE)

    def failing_rename(source, destination, **kwargs):
        raise OSError("Simulated replacement failure")

    monkeypatch.setattr(
        vault_module.os, "rename", failing_rename
    )

    with pytest.raises(CredentialError):
        vault.set("example", "fake-key")

    assert list(tmp_path.glob(".vault-*.tmp")) == []


def test_lock_file_has_restricted_permissions(tmp_path):
    path = tmp_path / "vault.json"
    CredentialVault(path, PASSPHRASE)

    lock_path = path.with_name(path.name + ".lock")

    assert stat.S_IMODE(lock_path.stat().st_mode) == 0o600


def test_concurrent_delete_and_update_preserve_consistency(
    tmp_path
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    path = tmp_path / "vault.json"

    first = CredentialVault(path, PASSPHRASE)
    second = CredentialVault(path, PASSPHRASE)

    first.set("remove_me", "fake-old-key")
    first.set("keep_me", "fake-keep-key")

    barrier = Barrier(2)

    def remove_provider():
        barrier.wait()
        return first.delete("remove_me")

    def update_provider():
        barrier.wait()
        second.set("new_provider", "fake-new-key")

    with ThreadPoolExecutor(max_workers=2) as executor:
        deletion = executor.submit(remove_provider)
        update = executor.submit(update_provider)

        assert deletion.result() is True
        update.result()

    reopened = CredentialVault(path, PASSPHRASE)

    assert reopened.get("remove_me") is None
    assert reopened.get("keep_me") == "fake-keep-key"
    assert reopened.get("new_provider") == "fake-new-key"


def test_directory_fsync_failure_reports_uncertain_commit(
    tmp_path, monkeypatch
):
    import cyhoedduss.credential_vault as vault_module

    path = tmp_path / "vault.json"
    vault = CredentialVault(path, PASSPHRASE)

    original_fsync = vault_module.os.fsync

    def failing_directory_fsync(descriptor):
        if stat.S_ISDIR(os.fstat(descriptor).st_mode):
            raise OSError("Simulated directory sync failure")
        return original_fsync(descriptor)

    monkeypatch.setattr(
        vault_module.os, "fsync", failing_directory_fsync
    )

    with pytest.raises(CredentialError, match="may have been committed"):
        vault.set("example", "fake-new-key")

    monkeypatch.setattr(
        vault_module.os, "fsync", original_fsync
    )

    reopened = CredentialVault(path, PASSPHRASE)
    assert reopened.get("example") == "fake-new-key"


def test_lock_descriptor_closes_when_unlock_fails(
    tmp_path, monkeypatch
):
    import cyhoedduss.credential_vault as vault_module

    path = tmp_path / "vault.json"
    vault = CredentialVault(path, PASSPHRASE)

    original_flock = vault_module.fcntl.flock
    original_close = vault_module.os.close
    tracked = []

    def tracking_flock(descriptor, operation):
        if operation == vault_module.fcntl.LOCK_EX:
            tracked.append(descriptor)
            return original_flock(descriptor, operation)

        if operation == vault_module.fcntl.LOCK_UN:
            raise OSError("Simulated unlock failure")

        return original_flock(descriptor, operation)

    def tracking_close(descriptor):
        if descriptor in tracked:
            tracked.remove(descriptor)
        return original_close(descriptor)

    monkeypatch.setattr(
        vault_module.fcntl, "flock", tracking_flock
    )
    monkeypatch.setattr(
        vault_module.os, "close", tracking_close
    )

    with pytest.raises(
        CredentialError, match="Unable to release vault lock"
    ):
        with vault._locked():
            pass

    assert tracked == []


def test_operation_error_is_not_replaced_by_unlock_error(
    tmp_path, monkeypatch
):
    import cyhoedduss.credential_vault as vault_module

    path = tmp_path / "vault.json"
    vault = CredentialVault(path, PASSPHRASE)

    original_flock = vault_module.fcntl.flock

    def failing_unlock(descriptor, operation):
        if operation == vault_module.fcntl.LOCK_UN:
            raise OSError("Simulated unlock failure")
        return original_flock(descriptor, operation)

    monkeypatch.setattr(
        vault_module.fcntl, "flock", failing_unlock
    )

    with pytest.raises(ValueError, match="original operation"):
        with vault._locked():
            raise ValueError("original operation")


def test_surrogate_passphrase_is_rejected(tmp_path):
    with pytest.raises(CredentialError, match="Invalid passphrase"):
        CredentialVault(
            tmp_path / "vault.json",
            "valid-length-passphrase-\ud800",
        )


def test_plaintext_size_limit_is_below_file_limit():
    assert CredentialVault.MAX_PLAINTEXT_SIZE < 750_000
    assert CredentialVault.MAX_PLAINTEXT_SIZE < (
        CredentialVault.MAX_FILE_SIZE
    )


def test_lock_descriptor_closes_when_acquisition_fails(
    tmp_path, monkeypatch
):
    import cyhoedduss.credential_vault as vault_module

    path = tmp_path / "vault.json"
    vault = CredentialVault(path, PASSPHRASE)

    original_flock = vault_module.fcntl.flock
    original_close = vault_module.os.close
    tracked = []

    def failing_flock(descriptor, operation):
        if operation == vault_module.fcntl.LOCK_EX:
            tracked.append(descriptor)
            raise OSError("Simulated acquisition failure")
        return original_flock(descriptor, operation)

    def tracking_close(descriptor):
        if descriptor in tracked:
            tracked.remove(descriptor)
        return original_close(descriptor)

    monkeypatch.setattr(
        vault_module.fcntl, "flock", failing_flock
    )
    monkeypatch.setattr(
        vault_module.os, "close", tracking_close
    )

    with pytest.raises(
        CredentialError, match="Unable to acquire vault lock"
    ):
        with vault._locked():
            pass

    assert tracked == []


def _write_credential_from_process(path, index):
    vault = CredentialVault(path, PASSPHRASE)
    vault.set(
        f"process_{index}",
        f"fake-process-key-{index}",
    )


def test_multiprocess_writes_preserve_all_credentials(tmp_path):
    from multiprocessing import Process

    path = str(tmp_path / "vault.json")

    CredentialVault(path, PASSPHRASE)

    processes = [
        Process(
            target=_write_credential_from_process,
            args=(path, index),
        )
        for index in range(4)
    ]

    for process in processes:
        process.start()

    for process in processes:
        process.join(timeout=30)

    try:
        assert all(not process.is_alive() for process in processes)
        assert all(process.exitcode == 0 for process in processes)

        reopened = CredentialVault(path, PASSPHRASE)

        for index in range(4):
            assert reopened.get(f"process_{index}") == (
                f"fake-process-key-{index}"
            )
    finally:
        for process in processes:
            if process.is_alive():
                process.terminate()
                process.join()


def test_hardlinked_vault_file_is_rejected(tmp_path):
    if not hasattr(os, "link"):
        pytest.skip("Hard links are unavailable on this platform.")
    path = tmp_path / "vault.json"
    alias = tmp_path / "vault-alias.json"
    CredentialVault(path, PASSPHRASE)
    os.link(path, alias)

    with pytest.raises(CredentialError):
        CredentialVault(path, PASSPHRASE)


def test_hardlinked_vault_lock_is_rejected(tmp_path):
    if not hasattr(os, "link"):
        pytest.skip("Hard links are unavailable on this platform.")
    path = tmp_path / "vault.json"
    CredentialVault(path, PASSPHRASE)

    lock_path = path.with_name(path.name + ".lock")
    alias = tmp_path / "lock-alias"
    os.link(lock_path, alias)

    with pytest.raises(CredentialError):
        CredentialVault(path, PASSPHRASE)


def test_symlinked_vault_parent_directory_is_rejected(tmp_path):
    real_directory = tmp_path / "real-vault-directory"
    linked_directory = tmp_path / "linked-vault-directory"
    real_directory.mkdir()
    linked_directory.symlink_to(
        real_directory,
        target_is_directory=True,
    )

    with pytest.raises(CredentialError):
        CredentialVault(
            linked_directory / "vault.json",
            PASSPHRASE,
        )


def test_vault_temporary_file_is_removed_after_failed_write(
    tmp_path, monkeypatch
):
    import cyhoedduss.credential_vault as vault_module

    path = tmp_path / "vault.json"
    vault = CredentialVault(path, PASSPHRASE)

    def failing_rename(source, destination, **kwargs):
        raise OSError("Simulated rename failure")

    monkeypatch.setattr(vault_module.os, "rename", failing_rename)

    with pytest.raises(CredentialError):
        vault.set("example", "fake-key")

    assert list(tmp_path.glob(".vault-*.tmp")) == []


def test_close_clears_vault_secret_references(tmp_path):
    vault = CredentialVault(tmp_path / "vault.json", PASSPHRASE)
    vault.set("example", "fake-key")

    vault.close()

    assert vault._credentials == {}
    assert vault._fernet is None
    assert vault._salt is None
    assert vault._passphrase is None
    assert vault._closed is True


def test_close_is_idempotent(tmp_path):
    vault = CredentialVault(tmp_path / "vault.json", PASSPHRASE)

    vault.close()
    vault.close()

    assert vault._closed is True


@pytest.mark.parametrize(
    "operation",
    [
        lambda vault: vault.set("example", "fake-key"),
        lambda vault: vault.get("example"),
        lambda vault: vault.delete("example"),
        lambda vault: vault.list_providers(),
    ],
)
def test_operations_rejected_after_close(tmp_path, operation):
    vault = CredentialVault(tmp_path / "vault.json", PASSPHRASE)
    vault.close()

    with pytest.raises(CredentialError, match="closed"):
        operation(vault)


def test_cloudflare_credentials_are_encrypted_and_persist(tmp_path):
    path = tmp_path / "vault.json"
    account_id = "a" * 32
    api_token = "fake-cloudflare-token-for-test"

    vault = CredentialVault(path, PASSPHRASE)
    vault.set_cloudflare_credentials(account_id, api_token)

    raw_file = path.read_text(encoding="utf-8")
    assert account_id not in raw_file
    assert api_token not in raw_file

    reopened = CredentialVault(path, PASSPHRASE)
    assert reopened.get_cloudflare_credentials() == {
        "account_id": account_id,
        "api_token": api_token,
    }
    assert reopened.list_providers() == ["cloudflare"]


def test_cloudflare_credentials_reject_invalid_account_id(tmp_path):
    vault = CredentialVault(tmp_path / "vault.json", PASSPHRASE)

    with pytest.raises(CredentialError):
        vault.set_cloudflare_credentials(
            "not-an-account-id", "fake-token"
        )

    assert vault.get_cloudflare_credentials() is None


def test_cloudflare_credentials_reject_invalid_token(tmp_path):
    vault = CredentialVault(tmp_path / "vault.json", PASSPHRASE)

    with pytest.raises(CredentialError):
        vault.set_cloudflare_credentials("a" * 32, "")

    assert vault.get_cloudflare_credentials() is None


def test_cloudflare_invalid_update_preserves_existing_credentials(tmp_path):
    vault = CredentialVault(tmp_path / "vault.json", PASSPHRASE)
    original = {
        "account_id": "b" * 32,
        "api_token": "original-fake-token",
    }
    vault.set_cloudflare_credentials(
        original["account_id"], original["api_token"]
    )

    with pytest.raises(CredentialError):
        vault.set_cloudflare_credentials("invalid", "replacement-token")

    assert vault.get_cloudflare_credentials() == original


def test_cloudflare_generic_set_is_rejected(tmp_path):
    vault = CredentialVault(tmp_path / "vault.json", PASSPHRASE)

    with pytest.raises(CredentialError):
        vault.set("cloudflare", "single-api-key")

    assert vault.get_cloudflare_credentials() is None


def test_deepseek_web_token_is_encrypted_and_persists(tmp_path):
    path = tmp_path / "vault.json"
    token = "fake-deepseek-web-token-for-test"
    vault = CredentialVault(path, PASSPHRASE)
    vault.set_deepseek_web_token(token)

    assert token not in path.read_text(encoding="utf-8")
    reopened = CredentialVault(path, PASSPHRASE)
    assert reopened.get_deepseek_web_token() == token
    assert reopened.list_providers() == ["deepseek_web"]


def test_deepseek_web_generic_set_is_rejected(tmp_path):
    vault = CredentialVault(tmp_path / "vault.json", PASSPHRASE)
    with pytest.raises(CredentialError):
        vault.set("deepseek_web", "fake-token")
    assert vault.get_deepseek_web_token() is None


def test_deepseek_web_rejects_invalid_token_values(tmp_path):
    vault = CredentialVault(tmp_path / "vault.json", PASSPHRASE)
    for token in ("", None, 123, "bad\x00token"):
        with pytest.raises(CredentialError):
            vault.set_deepseek_web_token(token)
    assert vault.get_deepseek_web_token() is None


def test_deepseek_web_invalid_update_preserves_existing_token(tmp_path):
    vault = CredentialVault(tmp_path / "vault.json", PASSPHRASE)
    vault.set_deepseek_web_token("original-fake-token")
    with pytest.raises(CredentialError):
        vault.set_deepseek_web_token("")
    assert vault.get_deepseek_web_token() == "original-fake-token"
