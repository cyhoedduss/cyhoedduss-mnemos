"""Tests for v3.6.0 Step 3: 0-token quick actions -> proposal card + confirmation."""

from __future__ import annotations

from datetime import datetime, timezone

from cyhoedduss.app import NexusApplication
from cyhoedduss.permission_policy import PermissionChoice, PermissionPolicy
from cyhoedduss.quick_actions import detect_quick_action

NOW = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)


def test_readonly_quick_actions_no_confirm():
    cases = [
        ("history list", "/history list"),
        ("lihat riwayat", "/history list"),
        ("lihat izin", "/izin list"),
        ("audit izin", "/izin audit"),
        ("mode keamanan", "/safety status"),
        ("status python", "/python status"),
        ("cek status", "/status"),
        ("lihat storage", "/storage list"),
        ("cek jadwal", "/schedule list"),
        ("status undo", "/undo status"),
    ]
    for phrase, expected_cmd in cases:
        act = detect_quick_action(phrase, now=NOW)
        assert act is not None and act.command == expected_cmd and act.needs_confirm is False


def test_mutating_quick_actions_require_confirm():
    cases = [
        ("python on", "/python on"),
        ("matikan python", "/python off"),
        ("aktifkan akses storage", "/storage access on"),
        ("storage off", "/storage access off"),
        ("pindah ke mode seimbang", "/safety seimbang"),
        ("mode aman", "/safety aman"),
        ("batalkan perubahan terakhir", "/undo"),
        ("cabut izin gemini history", "/izin cabut gemini history"),
    ]
    for phrase, expected_cmd in cases:
        act = detect_quick_action(phrase, now=NOW)
        assert act is not None and act.command == expected_cmd and act.needs_confirm is True


def test_schedule_proposals_match_scheduler_spec():
    a1 = detect_quick_action("ingatkan saya tiap jam 7 untuk minum air", now=NOW)
    assert a1 is not None and a1.needs_confirm is True and a1.schedule_spec == "daily@07:00"
    a2 = detect_quick_action("ingatkan saya besok jam 09:30 cek email", now=NOW)
    assert a2 is not None and a2.needs_confirm is True and a2.schedule_spec == "once@2026-12-28 09:30"
    a3 = detect_quick_action("jadwalkan tiap 2 jam istirahat mata", now=NOW)
    assert a3 is not None and a3.needs_confirm is True and a3.schedule_spec == "every:2h"
    a4 = detect_quick_action("ingatkan 30 menit lagi angkat jemuran", now=NOW)
    assert a4 is not None and a4.needs_confirm is True and a4.schedule_spec == "once@2026-12-27 10:30"


def test_security_sensitive_and_non_command_phrases_ignored():
    for phrase in (
        "ganti passphrase vault",
        "ubah password api key gemini",
        "buka brankas cyenc",
        "simpan kredensial token",
        "apa itu python?",
        "/python on",
        "ingatkan saya besok",
    ):
        assert detect_quick_action(phrase, now=NOW) is None


def test_handle_line_confirms_before_executing_quick_action():
    class _Cfg:
        def __init__(self): self.d = {"safety_mode": "safe"}
        def get(self, k, default=None): return self.d.get(k, default)
        def update(self, **kw): self.d.update(kw)

    class _FakeUI:
        def __init__(self, reply): self.reply = reply
        def stop_activity(self): pass
        def confirm(self, tool_name, preview="", arguments=None, choices=None, reason=""):
            return self.reply

    def _make_app(reply):
        app = object.__new__(NexusApplication)
        app.config = _Cfg()
        app.permission_policy = PermissionPolicy(None)
        app.outputs = []
        app.output = app.outputs.append
        app.interactive_terminal = True
        app._conversation_ui = _FakeUI(reply)
        app.chatted = []
        app._chat = app.chatted.append
        app._remind_pending_python = lambda: None
        return app

    app_deny = _make_app(PermissionChoice.DENY)
    app_deny.handle_line("pindah ke mode seimbang")
    assert app_deny.config.get("safety_mode") == "safe" and app_deny.chatted == []

    app_ok = _make_app(PermissionChoice.ALLOW_ONCE)
    app_ok.handle_line("pindah ke mode seimbang")
    assert app_ok.config.get("safety_mode") == "balanced" and app_ok.chatted == []
