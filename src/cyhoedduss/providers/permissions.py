import re

from ..errors import ValidationError


class ProviderPermissionManager:
    """Centralized, default-deny permissions for provider context sharing."""

    ALLOWED_PERMISSIONS = frozenset({"persona", "memory", "history"})

    def __init__(self):
        self._permissions = {}

    @staticmethod
    def _normalize_provider_id(provider_id):
        if not isinstance(provider_id, str):
            raise ValidationError("Invalid provider identifier.")

        provider_id = provider_id.strip().lower()

        if not re.fullmatch(r"[a-z0-9_.-]{1,64}", provider_id):
            raise ValidationError("Invalid provider identifier.")

        return provider_id

    @classmethod
    def _validate_permission(cls, permission):
        if (
            not isinstance(permission, str)
            or permission not in cls.ALLOWED_PERMISSIONS
        ):
            raise ValidationError("Invalid provider permission.")

        return permission

    def set_permission(self, provider_id, permission, allowed):
        provider_id = self._normalize_provider_id(provider_id)
        permission = self._validate_permission(permission)

        if type(allowed) is not bool:
            raise ValidationError("Permission value must be boolean.")

        permissions = self._permissions.setdefault(provider_id, {})

        if allowed:
            permissions[permission] = True
        else:
            permissions.pop(permission, None)

        if not permissions:
            self._permissions.pop(provider_id, None)

    def is_allowed(self, provider_id, permission):
        provider_id = self._normalize_provider_id(provider_id)
        permission = self._validate_permission(permission)

        return self._permissions.get(provider_id, {}).get(
            permission, False
        )

    def remove_provider(self, provider_id):
        provider_id = self._normalize_provider_id(provider_id)
        self._permissions.pop(provider_id, None)
