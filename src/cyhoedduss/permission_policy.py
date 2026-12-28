"""Unified permission decision policy for CYHOEDDUSS-MNEMOS (v3.5.0)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import json
import os
from pathlib import Path
import threading
from typing import Any, Callable


class ApprovalTier(str, Enum):
    SAFE = "safe"
    PRIVATE_DATA = "private_data"
    REVERSIBLE = "reversible"
    RISKY = "risky"
    LOCKED = "locked"


class PermissionChoice(str, Enum):
    ALLOW_ONCE = "allow_once"
    ALLOW_SESSION = "allow_session"
    ALLOW_PROVIDER = "allow_provider"
    DENY = "deny"
    TIMEOUT_DENY = "timeout_deny"


PRIVATE_DATA_CHOICES: tuple[PermissionChoice, ...] = (
    PermissionChoice.ALLOW_ONCE,
    PermissionChoice.ALLOW_SESSION,
    PermissionChoice.ALLOW_PROVIDER,
    PermissionChoice.DENY,
)
BINARY_CHOICES: tuple[PermissionChoice, ...] = (
    PermissionChoice.ALLOW_ONCE,
    PermissionChoice.DENY,
)

DEFAULT_TOOL_TIERS: dict[str, ApprovalTier] = {
    "get_current_time": ApprovalTier.SAFE,
    "get_system_status": ApprovalTier.SAFE,
    "list_workspace_files": ApprovalTier.SAFE,
    "read_workspace_file": ApprovalTier.SAFE,
    "list_storage_files": ApprovalTier.SAFE,
    "read_storage_file": ApprovalTier.SAFE,
    "search_storage": ApprovalTier.SAFE,
    "skill_view": ApprovalTier.SAFE,
    "skill_propose": ApprovalTier.SAFE,
    "manage_todo": ApprovalTier.SAFE,
    "muat_tool": ApprovalTier.SAFE,
    "generate_image": ApprovalTier.SAFE,
    "delegate_task": ApprovalTier.SAFE,
    "delegate_tasks": ApprovalTier.SAFE,
    "web_search": ApprovalTier.SAFE,
    "read_url": ApprovalTier.SAFE,
    "memory_search": ApprovalTier.PRIVATE_DATA,
    "history_search": ApprovalTier.PRIVATE_DATA,
    "write_storage_file": ApprovalTier.REVERSIBLE,
    "edit_storage_file": ApprovalTier.REVERSIBLE,
    "create_storage_dir": ApprovalTier.REVERSIBLE,
    "copy_storage_file": ApprovalTier.REVERSIBLE,
    "move_storage_file": ApprovalTier.RISKY,
    "trash_storage_file": ApprovalTier.RISKY,
    "run_storage_python": ApprovalTier.RISKY,
}

TOOL_TO_PROVIDER_PERMISSION: dict[str, str] = {
    "memory_search": "memory",
    "history_search": "history",
}

WEB_READ_TOOLS: frozenset[str] = frozenset({"web_search", "read_url", "delegate_task", "delegate_tasks"})
PRIVATE_DATA_TOOLS: frozenset[str] = frozenset({"memory_search", "history_search"})
# Read-only local file tools remain ApprovalTier.SAFE (no prompt to read),
# but mark session private_data taint so subsequent read_url / mutations escalate.
PRIVATE_DATA_TAINT_TOOLS: frozenset[str] = PRIVATE_DATA_TOOLS | frozenset(
    {"read_storage_file", "search_storage", "list_storage_files", "read_workspace_file"}
)
# Tool yang mengirim teks buatan model ke layanan luar.
OUTBOUND_TOOLS: frozenset[str] = frozenset({"read_url", "web_search", "generate_image"})
OUTBOUND_OR_MUTATING_TIERS: frozenset[ApprovalTier] = frozenset(
    {ApprovalTier.REVERSIBLE, ApprovalTier.RISKY}
)


def outbound_reason(tool_name: str) -> str:
    what = "URL lengkap" if tool_name == "read_url" else "seluruh teks yang dikirim"
    return f"eskalasi keamanan: {tool_name} setelah konteks menyentuh data pribadi (periksa {what})"


@dataclass
class ContextTaintState:
    web_tainted: bool = False
    private_data_tainted: bool = False
    turn_web_tainted: bool = False
    turn_private_data_tainted: bool = False
    memory_in_context: bool = False

    def mark_web(self) -> None:
        self.web_tainted = True
        self.turn_web_tainted = True

    def mark_private_data(self) -> None:
        self.private_data_tainted = True
        self.turn_private_data_tainted = True

    def mark_tool_used(self, tool_name: str) -> None:
        name = (tool_name or "").strip().lower()
        if name in WEB_READ_TOOLS:
            self.mark_web()
        elif name in PRIVATE_DATA_TAINT_TOOLS:
            self.mark_private_data()

    def reset_turn(self) -> None:
        self.turn_web_tainted = False
        self.turn_private_data_tainted = False

    def reset_session(self) -> None:
        self.memory_in_context = False
        self.web_tainted = False
        self.private_data_tainted = False
        self.turn_web_tainted = False
        self.turn_private_data_tainted = False

    def active_flags(self, *, turn_only: bool = False) -> tuple[str, ...]:
        flags: list[str] = []
        web = self.turn_web_tainted if turn_only else (self.web_tainted or self.turn_web_tainted)
        priv = (
            self.turn_private_data_tainted
            if turn_only
            else (self.private_data_tainted or self.turn_private_data_tainted)
        )
        if web:
            flags.append("web")
        if priv:
            flags.append("private_data")
        return tuple(flags)


@dataclass(frozen=True)
class PermissionDecision:
    allowed: bool
    requires_confirmation: bool
    tier: ApprovalTier
    choices: tuple[PermissionChoice, ...] = ()
    reason: str = ""
    taint_escalated: bool = False
    taint_flags: tuple[str, ...] = ()
    scope: str = "policy"


@dataclass
class PermissionAuditLog:
    path: Path | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _memory_entries: list[dict[str, Any]] = field(default_factory=list, init=False, repr=False)

    @staticmethod
    def _sanitize_text(value: Any, *, max_len: int = 120) -> str:
        text = str(value or "").replace("\n", " ").replace("\r", " ").strip()
        if len(text) > max_len:
            return text[:max_len] + "..."
        return text

    def record(
        self,
        *,
        tool: str,
        tier: ApprovalTier | str,
        decision: str,
        provider: str | None = None,
        scope: str = "once",
        taint_flags: tuple[str, ...] | list[str] = (),
        reason: str = "",
    ) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "tool": self._sanitize_text(tool, max_len=64),
            "tier": tier.value if isinstance(tier, ApprovalTier) else self._sanitize_text(tier, max_len=32),
            "provider": self._sanitize_text(provider or "-", max_len=64).lower(),
            "decision": self._sanitize_text(decision, max_len=32),
            "scope": self._sanitize_text(scope, max_len=32),
            "taint_flags": [
                self._sanitize_text(flag, max_len=32) for flag in (taint_flags or ())
            ],
            "reason": self._sanitize_text(reason, max_len=160),
        }
        with self._lock:
            self._memory_entries.append(entry)
            if len(self._memory_entries) > 500:
                self._memory_entries = self._memory_entries[-500:]
            if self.path is not None:
                try:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    with open(self.path, "a", encoding="utf-8") as fh:
                        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
                    try:
                        os.chmod(self.path, 0o600)
                    except OSError:
                        pass
                except OSError:
                    pass
        return entry

    def read_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        with self._lock:
            if self.path is not None and self.path.exists():
                entries: list[dict[str, Any]] = []
                try:
                    with open(self.path, "r", encoding="utf-8") as fh:
                        for line in fh:
                            line = line.strip()
                            if not line:
                                continue
                            try:
                                parsed = json.loads(line)
                            except json.JSONDecodeError:
                                continue
                            if isinstance(parsed, dict):
                                entries.append(parsed)
                    return entries[-limit:]
                except OSError:
                    pass
            return list(self._memory_entries[-limit:])

    def stats_by_tool(self) -> dict[str, dict[str, int]]:
        counts: dict[str, Counter[str]] = {}
        for entry in self.read_recent(limit=500):
            tool = str(entry.get("tool") or "-")
            decision = str(entry.get("decision") or "-")
            counts.setdefault(tool, Counter())[decision] += 1
        return {tool: dict(counter) for tool, counter in counts.items()}


class PermissionPolicy:
    def __init__(
        self,
        provider_permissions: Any,
        *,
        audit_log: PermissionAuditLog | None = None,
        taint_state: ContextTaintState | None = None,
        tool_tiers: dict[str, ApprovalTier] | None = None,
        undo_ready: bool = False,
    ) -> None:
        self.provider_permissions = provider_permissions
        self.audit_log = audit_log or PermissionAuditLog()
        self.taint = taint_state or ContextTaintState()
        self._tool_tiers = dict(DEFAULT_TOOL_TIERS)
        if tool_tiers:
            self._tool_tiers.update(tool_tiers)
        self.undo_ready = bool(undo_ready)
        self._session_grants: dict[str, set[str]] = {}

    @staticmethod
    def _norm(value: str | None) -> str:
        return str(value or "").strip().lower()

    def classify(self, tool_name: str, *, default_tier: ApprovalTier = ApprovalTier.RISKY) -> ApprovalTier:
        return self._tool_tiers.get(self._norm(tool_name), default_tier)

    @staticmethod
    def choices_for(tier: ApprovalTier) -> tuple[PermissionChoice, ...]:
        if tier == ApprovalTier.PRIVATE_DATA:
            return PRIVATE_DATA_CHOICES
        if tier in (ApprovalTier.REVERSIBLE, ApprovalTier.RISKY):
            return BINARY_CHOICES
        return ()

    def is_provider_allowed(self, provider_id: str, permission: str) -> bool:
        pid = self._norm(provider_id)
        perm = self._norm(permission)
        if not pid or not perm:
            return False
        if perm in self._session_grants.get(pid, set()):
            return True
        if self.provider_permissions is None:
            return False
        try:
            return bool(self.provider_permissions.is_allowed(pid, perm))
        except Exception:
            return False

    def set_provider_permission(
        self,
        provider_id: str,
        permission: str,
        allowed: bool,
        *,
        persist_fn: Callable[[str, bool], None] | None = None,
    ) -> None:
        pid = self._norm(provider_id)
        perm = self._norm(permission)
        if not pid or not perm:
            return
        if self.provider_permissions is not None:
            self.provider_permissions.set_permission(pid, perm, bool(allowed))
        if not allowed:
            self._session_grants.get(pid, set()).discard(perm)
            if not self._session_grants.get(pid):
                self._session_grants.pop(pid, None)
        if persist_fn is not None:
            persist_fn(pid, bool(allowed))
        self.audit_log.record(
            tool=f"permission:{perm}",
            tier=ApprovalTier.PRIVATE_DATA,
            decision="allow_provider" if allowed else "revoke",
            provider=pid,
            scope="provider",
            taint_flags=self.taint.active_flags(),
            reason="manual_update",
        )

    def restore_memory_permissions(self, provider_ids: list[str] | tuple[str, ...], enabled: bool) -> None:
        if not enabled or self.provider_permissions is None:
            return
        for pid in provider_ids:
            clean = self._norm(pid)
            if clean and clean != "deepseek_web":
                self.provider_permissions.set_permission(clean, "memory", True)

    def restore_history_permissions(self, provider_ids: list[str] | tuple[str, ...]) -> None:
        if self.provider_permissions is None:
            return
        for pid in provider_ids:
            clean = self._norm(pid)
            if clean:
                self.provider_permissions.set_permission(clean, "history", True)

    def evaluate(
        self,
        tool_name: str,
        *,
        provider_id: str | None = None,
        taint: ContextTaintState | None = None,
        force_confirm: bool = False,
        undo_ready: bool | None = None,
        confirm_reason: str = "",
    ) -> PermissionDecision:
        name = self._norm(tool_name)
        pid = self._norm(provider_id)
        tier = self.classify(name)
        state = taint or self.taint
        flags = state.active_flags()
        effective_undo = self.undo_ready if undo_ready is None else bool(undo_ready)

        if tier == ApprovalTier.LOCKED:
            return PermissionDecision(
                allowed=False,
                requires_confirmation=False,
                tier=tier,
                choices=(),
                reason=confirm_reason or "aksi terkunci dan tidak boleh dijalankan otomatis",
                taint_escalated=False,
                taint_flags=flags,
                scope="locked",
            )

        # Escalate read_url whenever the session has touched private data (exfiltration guard).
        if name in OUTBOUND_TOOLS and state.private_data_tainted:
            return PermissionDecision(
                allowed=False,
                requires_confirmation=True,
                tier=tier,
                choices=BINARY_CHOICES,
                reason=confirm_reason or outbound_reason(name),
                taint_escalated=True,
                taint_flags=flags,
                scope="prompt",
            )

        if tier == ApprovalTier.SAFE and not force_confirm:
            return PermissionDecision(
                allowed=True,
                requires_confirmation=False,
                tier=tier,
                choices=(),
                reason=confirm_reason or "aman (otomatis)",
                taint_escalated=False,
                taint_flags=flags,
                scope="auto",
            )

        if tier == ApprovalTier.PRIVATE_DATA and not force_confirm:
            perm_key = TOOL_TO_PROVIDER_PERMISSION.get(name, name)
            if pid and self.is_provider_allowed(pid, perm_key):
                scope = "session" if perm_key in self._session_grants.get(pid, set()) else "provider"
                return PermissionDecision(
                    allowed=True,
                    requires_confirmation=False,
                    tier=tier,
                    choices=(),
                    reason=confirm_reason or f"diizinkan untuk {scope}",
                    taint_escalated=False,
                    taint_flags=flags,
                    scope=scope,
                )
            return PermissionDecision(
                allowed=False,
                requires_confirmation=True,
                tier=tier,
                choices=PRIVATE_DATA_CHOICES,
                reason=confirm_reason or "memerlukan izin akses data pribadi",
                taint_escalated=False,
                taint_flags=flags,
                scope="prompt",
            )

        taint_escalated = bool(flags) and tier in OUTBOUND_OR_MUTATING_TIERS

        if tier == ApprovalTier.REVERSIBLE and effective_undo and not force_confirm and not taint_escalated:
            return PermissionDecision(
                allowed=True,
                requires_confirmation=False,
                tier=tier,
                choices=(),
                reason=confirm_reason or "bisa dibatalkan (/undo aktif)",
                taint_escalated=False,
                taint_flags=flags,
                scope="auto_reversible",
            )

        reason = confirm_reason
        if not reason:
            if taint_escalated:
                reason = f"eskalasi keamanan: konteks sudah menyentuh {', '.join(flags)}"
            elif tier == ApprovalTier.REVERSIBLE:
                reason = "konfirmasi sekali diperlukan sebelum /undo aktif"
            elif tier == ApprovalTier.RISKY:
                reason = "aksi berisiko selalu memerlukan konfirmasi"
            else:
                reason = "memerlukan konfirmasi"

        return PermissionDecision(
            allowed=False,
            requires_confirmation=True,
            tier=tier,
            choices=self.choices_for(tier) or BINARY_CHOICES,
            reason=reason,
            taint_escalated=taint_escalated,
            taint_flags=flags,
            scope="prompt",
        )

    def apply_choice(
        self,
        tool_name: str,
        choice: PermissionChoice | str,
        *,
        provider_id: str | None = None,
        persist_fn: Callable[[str, bool], None] | None = None,
        reason: str = "",
    ) -> bool:
        name = self._norm(tool_name)
        pid = self._norm(provider_id)
        tier = self.classify(name)
        parsed = choice if isinstance(choice, PermissionChoice) else PermissionChoice(str(choice))
        flags = self.taint.active_flags()

        if tier == ApprovalTier.LOCKED:
            self.audit_log.record(
                tool=name, tier=tier, decision=PermissionChoice.DENY.value,
                provider=pid, scope="locked", taint_flags=flags, reason=reason or "locked",
            )
            return False

        if parsed in (PermissionChoice.DENY, PermissionChoice.TIMEOUT_DENY):
            self.audit_log.record(
                tool=name, tier=tier, decision=parsed.value, provider=pid, scope="once",
                taint_flags=flags,
                reason=reason or ("timeout_default_deny" if parsed == PermissionChoice.TIMEOUT_DENY else "user_denied"),
            )
            return False

        if parsed == PermissionChoice.ALLOW_ONCE:
            self.taint.mark_tool_used(name)
            self.audit_log.record(
                tool=name, tier=tier, decision=parsed.value, provider=pid, scope="once",
                taint_flags=self.taint.active_flags(), reason=reason or "user_allowed_once",
            )
            return True

        if tier != ApprovalTier.PRIVATE_DATA:
            self.audit_log.record(
                tool=name, tier=tier, decision=PermissionChoice.DENY.value, provider=pid,
                scope="rejected_scope", taint_flags=flags,
                reason=f"scope '{parsed.value}' tidak diizinkan untuk tier '{tier.value}'",
            )
            return False

        perm_key = TOOL_TO_PROVIDER_PERMISSION.get(name, name)
        if parsed == PermissionChoice.ALLOW_SESSION:
            if pid:
                self._session_grants.setdefault(pid, set()).add(perm_key)
            self.taint.mark_tool_used(name)
            self.audit_log.record(
                tool=name, tier=tier, decision=parsed.value, provider=pid, scope="session",
                taint_flags=self.taint.active_flags(), reason=reason or "user_allowed_session",
            )
            return True

        if parsed == PermissionChoice.ALLOW_PROVIDER:
            if pid and self.provider_permissions is not None:
                self.provider_permissions.set_permission(pid, perm_key, True)
            if pid and persist_fn is not None:
                persist_fn(pid, True)
            self.taint.mark_tool_used(name)
            self.audit_log.record(
                tool=name, tier=tier, decision=parsed.value, provider=pid, scope="provider",
                taint_flags=self.taint.active_flags(), reason=reason or "user_allowed_provider",
            )
            return True

        return False

    def record_auto_decision(
        self,
        tool_name: str,
        decision: PermissionDecision,
        *,
        provider_id: str | None = None,
    ) -> None:
        self.taint.mark_tool_used(tool_name)
        self.audit_log.record(
            tool=tool_name,
            tier=decision.tier,
            decision="auto_allow" if decision.allowed else "auto_deny",
            provider=provider_id,
            scope=decision.scope,
            taint_flags=self.taint.active_flags(),
            reason=decision.reason,
        )

    def list_grants(self, provider_id: str | None = None) -> dict[str, dict[str, list[str]]]:
        target = self._norm(provider_id) if provider_id else None
        result: dict[str, dict[str, list[str]]] = {}
        providers = set(self._session_grants.keys())
        raw_perms = getattr(self.provider_permissions, "_permissions", {}) or {}
        if isinstance(raw_perms, dict):
            providers.update(raw_perms.keys())
        for pid in sorted(providers):
            if target and pid != target:
                continue
            session_list = sorted(self._session_grants.get(pid, set()))
            persisted = sorted(k for k, v in (raw_perms.get(pid, {}) or {}).items() if v)
            if session_list or persisted:
                result[pid] = {"session": session_list, "provider": persisted}
        return result

    def revoke(
        self,
        provider_id: str,
        permission: str | None = None,
        *,
        persist_fn: Callable[[str, bool], None] | None = None,
    ) -> bool:
        pid = self._norm(provider_id)
        if not pid:
            return False
        changed = False
        if permission is None:
            if pid in self._session_grants:
                self._session_grants.pop(pid, None)
                changed = True
            raw_perms = getattr(self.provider_permissions, "_permissions", {}) or {}
            if pid in raw_perms:
                for perm_key in list(raw_perms.get(pid, {}).keys()):
                    self.provider_permissions.set_permission(pid, perm_key, False)
                    changed = True
                    if persist_fn is not None and perm_key == "history":
                        persist_fn(pid, False)
        else:
            perm = self._norm(permission)
            if perm in self._session_grants.get(pid, set()):
                self._session_grants[pid].discard(perm)
                if not self._session_grants[pid]:
                    self._session_grants.pop(pid, None)
                changed = True
            if self.provider_permissions is not None and self.provider_permissions.is_allowed(pid, perm):
                self.provider_permissions.set_permission(pid, perm, False)
                changed = True
            if persist_fn is not None and perm == "history":
                persist_fn(pid, False)
        if changed:
            self.audit_log.record(
                tool=f"permission:{permission or 'all'}",
                tier=ApprovalTier.PRIVATE_DATA,
                decision="revoke",
                provider=pid,
                scope="provider",
                taint_flags=self.taint.active_flags(),
                reason="manual_revoke",
            )
        return changed


CHOICE_TOKEN_MAP: dict[str, PermissionChoice] = {
    "allow_once": PermissionChoice.ALLOW_ONCE,
    "once": PermissionChoice.ALLOW_ONCE,
    "allow": PermissionChoice.ALLOW_ONCE,
    "ya": PermissionChoice.ALLOW_ONCE,
    "allow_session": PermissionChoice.ALLOW_SESSION,
    "session": PermissionChoice.ALLOW_SESSION,
    "sess": PermissionChoice.ALLOW_SESSION,
    "sesi": PermissionChoice.ALLOW_SESSION,
    "allow_provider": PermissionChoice.ALLOW_PROVIDER,
    "provider": PermissionChoice.ALLOW_PROVIDER,
    "prov": PermissionChoice.ALLOW_PROVIDER,
    "selalu": PermissionChoice.ALLOW_PROVIDER,
    "always": PermissionChoice.ALLOW_PROVIDER,
    "deny": PermissionChoice.DENY,
    "tidak": PermissionChoice.DENY,
    "tolak": PermissionChoice.DENY,
    "no": PermissionChoice.DENY,
}


def format_permission_prompt(choices: tuple[PermissionChoice, ...] | None = None) -> str:
    import os as _pm_os
    if _pm_os.environ.get("NO_COLOR"):
        if choices and len(choices) == 4:
            return "[1] Ya [2] Sesi [3] Selalu [4] Tidak > "
        return "[1] Ya  [2] Tidak > "
    g = "\033[1;38;2;255;215;0m"
    r = "\033[0m"
    if choices and len(choices) == 4:
        return f"{g}[1]{r} Ya {g}[2]{r} Sesi {g}[3]{r} Selalu {g}[4]{r} Tidak > "
    return f"{g}[1]{r} Ya  {g}[2]{r} Tidak > "


def parse_permission_choice(
    raw: str,
    choices: tuple[PermissionChoice, ...] | None = None,
) -> PermissionChoice:
    text = str(raw or "").strip().lower()
    if not text:
        return PermissionChoice.DENY
    is_four = bool(choices and len(choices) == 4)
    if is_four:
        if text in {"1", "y", "ya", "yes", "once", "sekali"}:
            return PermissionChoice.ALLOW_ONCE
        if text in {"2", "s", "sesi", "session", "sess"}:
            return PermissionChoice.ALLOW_SESSION
        if text in {"3", "a", "p", "selalu", "always", "provider", "prov"}:
            return PermissionChoice.ALLOW_PROVIDER
        return PermissionChoice.DENY
    if text in {"1", "y", "ya", "yes", "once", "sekali"}:
        return PermissionChoice.ALLOW_ONCE
    return PermissionChoice.DENY


def normalize_choice_token(
    token: Any,
    choices: tuple[PermissionChoice, ...] | None = None,
) -> PermissionChoice | None:
    if isinstance(token, PermissionChoice):
        parsed = token
    elif isinstance(token, bool):
        parsed = PermissionChoice.ALLOW_ONCE if token else PermissionChoice.DENY
    elif isinstance(token, str):
        parsed = CHOICE_TOKEN_MAP.get(token.strip().lower())
    else:
        parsed = None
    if parsed is None:
        return None
    if parsed in (PermissionChoice.ALLOW_SESSION, PermissionChoice.ALLOW_PROVIDER):
        if choices is not None and parsed not in choices:
            return PermissionChoice.DENY
    return parsed


def choice_label_id(choice: PermissionChoice | bool | None) -> str:
    if choice is None:
        return "Kedaluwarsa (ditolak otomatis)"
    if isinstance(choice, bool):
        return "Diizinkan" if choice else "Ditolak"
    return {
        PermissionChoice.ALLOW_ONCE: "Diizinkan sekali",
        PermissionChoice.ALLOW_SESSION: "Diizinkan untuk sesi ini",
        PermissionChoice.ALLOW_PROVIDER: "Diizinkan selalu (provider ini)",
        PermissionChoice.DENY: "Ditolak",
        PermissionChoice.TIMEOUT_DENY: "Kedaluwarsa (ditolak otomatis)",
    }.get(choice, "Ditolak")
