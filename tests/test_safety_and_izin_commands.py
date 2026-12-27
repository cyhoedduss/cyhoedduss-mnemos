"""Tests for v3.6.0 Step 2: /safety, /izin commands and setup menu helpers."""

from __future__ import annotations

from cyhoedduss.app import NexusApplication
from cyhoedduss.permission_policy import PermissionChoice, PermissionPolicy


class _FakeConfig:
    def __init__(self, data=None):
        self.data = dict(data or {"safety_mode": "safe"})

    def get(self, key, default=None):
        return self.data.get(key, default)

    def update(self, **kwargs):
        self.data.update(kwargs)


class _FakePermManager:
    def __init__(self):
        self._permissions = {}

    def is_allowed(self, pid, perm):
        return bool(self._permissions.get(pid, {}).get(perm, False))

    def set_permission(self, pid, perm, allowed):
        self._permissions.setdefault(pid, {})[perm] = bool(allowed)


def _make_app():
    app = object.__new__(NexusApplication)
    app.config = _FakeConfig({"safety_mode": "safe"})
    app.permission_policy = PermissionPolicy(_FakePermManager())
    app.outputs = []
    app.output = app.outputs.append
    app.persisted = []
    app._persist_history_provider = lambda pid, allowed: app.persisted.append((pid, allowed))
    return app


def test_safety_command_toggles_config_and_undo_ready():
    app = _make_app()
    app.handle_line("/safety status")
    assert "Aman" in app.outputs[-1]
    assert app.permission_policy.undo_ready is False

    app.handle_line("/safety seimbang")
    assert app.config.get("safety_mode") == "balanced"
    assert app.permission_policy.undo_ready is True
    assert "Seimbang" in app.outputs[-1]

    app.handle_line("/safety safe")
    assert app.config.get("safety_mode") == "safe"
    assert app.permission_policy.undo_ready is False
    assert "Aman" in app.outputs[-1]

    app.handle_line("/safety ngawur")
    assert "Gunakan /safety" in app.outputs[-1]
    assert app.config.get("safety_mode") == "safe"


def test_izin_list_revoke_and_audit():
    app = _make_app()
    policy = app.permission_policy

    app.handle_line("/izin")
    assert "Belum ada izin" in app.outputs[-1]

    policy.apply_choice("memory_search", PermissionChoice.ALLOW_SESSION, provider_id="gemini")
    policy.apply_choice(
        "history_search",
        PermissionChoice.ALLOW_PROVIDER,
        provider_id="gemini",
        persist_fn=app._persist_history_provider,
    )

    app.handle_line("/izin list")
    listing = app.outputs[-1]
    assert "gemini" in listing
    assert "memory" in listing
    assert "history" in listing

    app.handle_line("/izin cabut gemini history")
    assert "berhasil dicabut" in app.outputs[-1]
    assert ("gemini", False) in app.persisted
    grants_after = policy.list_grants("gemini")
    assert "history" not in grants_after.get("gemini", {}).get("provider", [])
    assert "memory" in grants_after.get("gemini", {}).get("session", [])

    app.handle_line("/izin audit")
    assert "Ringkasan audit izin:" in app.outputs[-1]
    assert "permission:history" in app.outputs[-1]

    app.handle_line("/izin cabut gemini")
    assert policy.list_grants("gemini") == {}
