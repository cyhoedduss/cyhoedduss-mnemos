import pytest

from cyhoedduss.errors import ValidationError
from cyhoedduss.providers.permissions import ProviderPermissionManager


def test_permissions_are_disabled_by_default():
    manager = ProviderPermissionManager()
    assert manager.is_allowed("provider-a", "persona") is False


def test_permissions_are_isolated_by_provider():
    manager = ProviderPermissionManager()

    manager.set_permission("provider-a", "persona", True)
    manager.set_permission("provider-a", "memory", True)

    assert manager.is_allowed("provider-a", "persona") is True
    assert manager.is_allowed("provider-a", "memory") is True
    assert manager.is_allowed("provider-b", "persona") is False
    assert manager.is_allowed("provider-b", "memory") is False

def test_persona_and_memory_permissions_are_supported_default_deny():
    manager = ProviderPermissionManager()
    assert manager.ALLOWED_PERMISSIONS == frozenset({"persona", "memory", "history"})
    assert manager.is_allowed("provider-a", "history") is False
    assert manager.is_allowed("provider-a", "memory") is False
    manager.set_permission("provider-a", "memory", True)
    assert manager.is_allowed("provider-a", "memory") is True
    manager.set_permission("provider-a", "memory", False)
    assert manager.is_allowed("provider-a", "memory") is False


def test_permission_can_be_revoked():
    manager = ProviderPermissionManager()
    manager.set_permission("provider-a", "persona", True)
    manager.set_permission("provider-a", "persona", False)
    assert manager.is_allowed("provider-a", "persona") is False


def test_provider_removal_clears_all_permissions():
    manager = ProviderPermissionManager()
    manager.set_permission("provider-a", "persona", True)
    manager.remove_provider("provider-a")
    assert manager.is_allowed("provider-a", "persona") is False


@pytest.mark.parametrize("provider_id", ["", "bad id", "../provider", None])
def test_invalid_provider_id_is_rejected(provider_id):
    manager = ProviderPermissionManager()

    with pytest.raises(ValidationError):
        manager.set_permission(provider_id, "persona", True)


def test_unknown_permission_type_is_rejected():
    manager = ProviderPermissionManager()

    with pytest.raises(ValidationError):
        manager.set_permission("provider-a", "credentials", True)


@pytest.mark.parametrize("allowed", [1, "true", None])
def test_permission_value_must_be_boolean(allowed):
    manager = ProviderPermissionManager()

    with pytest.raises(ValidationError):
        manager.set_permission("provider-a", "persona", allowed)
