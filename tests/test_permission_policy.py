"""Unit tests for cyhoedduss.permission_policy (MNEMOS v3.5.0 Step 1)."""

import json
from pathlib import Path

from cyhoedduss.permission_policy import (
    ApprovalTier,
    BINARY_CHOICES,
    ContextTaintState,
    PRIVATE_DATA_CHOICES,
    PermissionAuditLog,
    PermissionChoice,
    PermissionPolicy,
)
from cyhoedduss.providers.permissions import ProviderPermissionManager


def test_classify_all_tiers():
    policy = PermissionPolicy(ProviderPermissionManager())
    assert policy.classify("read_storage_file") == ApprovalTier.SAFE
    assert policy.classify("web_search") == ApprovalTier.SAFE
    assert policy.classify("memory_search") == ApprovalTier.PRIVATE_DATA
    assert policy.classify("history_search") == ApprovalTier.PRIVATE_DATA
    assert policy.classify("write_storage_file") == ApprovalTier.REVERSIBLE
    assert policy.classify("edit_storage_file") == ApprovalTier.REVERSIBLE
    assert policy.classify("create_storage_dir") == ApprovalTier.REVERSIBLE
    assert policy.classify("copy_storage_file") == ApprovalTier.REVERSIBLE
    assert policy.classify("move_storage_file") == ApprovalTier.RISKY
    assert policy.classify("trash_storage_file") == ApprovalTier.RISKY
    assert policy.classify("run_storage_python") == ApprovalTier.RISKY
    assert policy.classify("unknown_tool") == ApprovalTier.RISKY


def test_reversible_requires_confirmation_until_undo_ready():
    policy = PermissionPolicy(ProviderPermissionManager(), undo_ready=False)
    d1 = policy.evaluate("write_storage_file", provider_id="gemini")
    assert d1.allowed is False
    assert d1.requires_confirmation is True
    assert d1.tier == ApprovalTier.REVERSIBLE
    assert d1.choices == BINARY_CHOICES

    d2 = policy.evaluate("write_storage_file", provider_id="gemini", undo_ready=True)
    assert d2.allowed is True
    assert d2.requires_confirmation is False
    assert d2.scope == "auto_reversible"


def test_taint_escalates_even_when_undo_ready():
    taint = ContextTaintState()
    taint.mark_tool_used("web_search")
    assert "web" in taint.active_flags()

    policy = PermissionPolicy(ProviderPermissionManager(), taint_state=taint, undo_ready=True)
    d = policy.evaluate("write_storage_file", provider_id="gemini")
    assert d.allowed is False
    assert d.requires_confirmation is True
    assert d.taint_escalated is True
    assert "web" in d.taint_flags

    taint.reset_turn()
    assert taint.active_flags(turn_only=True) == ()
    assert "web" in taint.active_flags(turn_only=False)
    taint.reset_session()
    assert taint.active_flags() == ()


def test_private_data_choices_and_provider_isolation():
    mgr = ProviderPermissionManager()
    persisted = []
    policy = PermissionPolicy(mgr)

    d_init = policy.evaluate("history_search", provider_id="gemini")
    assert d_init.requires_confirmation is True
    assert d_init.choices == PRIVATE_DATA_CHOICES

    assert policy.apply_choice("history_search", PermissionChoice.ALLOW_SESSION, provider_id="gemini") is True
    assert policy.evaluate("history_search", provider_id="gemini").allowed is True
    assert policy.evaluate("history_search", provider_id="groq").allowed is False

    assert (
        policy.apply_choice(
            "history_search",
            PermissionChoice.ALLOW_PROVIDER,
            provider_id="groq",
            persist_fn=lambda pid, on: persisted.append((pid, on)),
        )
        is True
    )
    assert mgr.is_allowed("groq", "history") is True
    assert persisted == [("groq", True)]

    grants = policy.list_grants()
    assert grants["gemini"]["session"] == ["history"]
    assert grants["groq"]["provider"] == ["history"]

    assert policy.revoke("groq", "history", persist_fn=lambda pid, on: persisted.append((pid, on))) is True
    assert mgr.is_allowed("groq", "history") is False
    assert persisted[-1] == ("groq", False)


def test_risky_never_accepts_session_or_provider_scope():
    mgr = ProviderPermissionManager()
    policy = PermissionPolicy(mgr)
    assert policy.apply_choice("run_storage_python", PermissionChoice.ALLOW_SESSION, provider_id="gemini") is False
    assert policy.apply_choice("trash_storage_file", PermissionChoice.ALLOW_PROVIDER, provider_id="gemini") is False
    assert policy.apply_choice("trash_storage_file", PermissionChoice.ALLOW_ONCE, provider_id="gemini") is True
    assert policy.apply_choice("trash_storage_file", PermissionChoice.TIMEOUT_DENY, provider_id="gemini") is False


def test_audit_log_is_secret_free_and_summarizes(tmp_path: Path):
    log_path = tmp_path / "permission_audit.jsonl"
    audit = PermissionAuditLog(path=log_path)
    policy = PermissionPolicy(ProviderPermissionManager(), audit_log=audit)

    policy.apply_choice("write_storage_file", PermissionChoice.ALLOW_ONCE, provider_id="gemini")
    policy.apply_choice("trash_storage_file", PermissionChoice.DENY, provider_id="gemini")
    policy.apply_choice("trash_storage_file", PermissionChoice.TIMEOUT_DENY, provider_id="gemini")

    raw = log_path.read_text(encoding="utf-8")
    lines = [json.loads(line) for line in raw.strip().splitlines()]
    assert len(lines) == 3
    for entry in lines:
        assert set(entry.keys()) == {
            "ts", "tool", "tier", "provider", "decision", "scope", "taint_flags", "reason"
        }

    stats = audit.stats_by_tool()
    assert stats["write_storage_file"]["allow_once"] == 1
    assert stats["trash_storage_file"]["deny"] == 1
    assert stats["trash_storage_file"]["timeout_deny"] == 1
