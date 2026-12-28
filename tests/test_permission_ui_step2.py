"""Unit tests for MNEMOS v3.5.0 Step 2: one-tap permission UI across channels."""

import threading

from cyhoedduss.permission_policy import (
    BINARY_CHOICES,
    PRIVATE_DATA_CHOICES,
    PermissionChoice,
    choice_label_id,
    format_permission_prompt,
    normalize_choice_token,
    parse_permission_choice,
)
from cyhoedduss.telegram_bot.client import build_tool_confirm_keyboard
from cyhoedduss.telegram_bot.conversation_ui import TelegramConversationUI
from cyhoedduss.web_chat.conversation_ui import WebChatConversationUI


def test_terminal_prompt_width_and_parser():
    p4 = format_permission_prompt(PRIVATE_DATA_CHOICES)
    p2 = format_permission_prompt(BINARY_CHOICES)
    import re as _re; assert len(_re.sub(r"\x1b\[[0-9;]*m", "", p4)) <= 42
    assert len(_re.sub(r"\x1b\[[0-9;]*m", "", p2)) <= 24

    assert parse_permission_choice("1", PRIVATE_DATA_CHOICES) == PermissionChoice.ALLOW_ONCE
    assert parse_permission_choice("2", PRIVATE_DATA_CHOICES) == PermissionChoice.ALLOW_SESSION
    assert parse_permission_choice("3", PRIVATE_DATA_CHOICES) == PermissionChoice.ALLOW_PROVIDER
    assert parse_permission_choice("4", PRIVATE_DATA_CHOICES) == PermissionChoice.DENY
    assert parse_permission_choice("", PRIVATE_DATA_CHOICES) == PermissionChoice.DENY
    assert parse_permission_choice("asal", PRIVATE_DATA_CHOICES) == PermissionChoice.DENY
    assert parse_permission_choice("ya", BINARY_CHOICES) == PermissionChoice.ALLOW_ONCE
    assert parse_permission_choice("2", BINARY_CHOICES) == PermissionChoice.DENY
    assert parse_permission_choice("3", BINARY_CHOICES) == PermissionChoice.DENY


def test_normalize_choice_token_and_risky_guard():
    assert normalize_choice_token("sess", PRIVATE_DATA_CHOICES) == PermissionChoice.ALLOW_SESSION
    assert normalize_choice_token("prov", PRIVATE_DATA_CHOICES) == PermissionChoice.ALLOW_PROVIDER
    assert normalize_choice_token("sess", BINARY_CHOICES) == PermissionChoice.DENY
    assert normalize_choice_token("prov", BINARY_CHOICES) == PermissionChoice.DENY
    assert normalize_choice_token("allow", BINARY_CHOICES) == PermissionChoice.ALLOW_ONCE
    assert normalize_choice_token("unknown", BINARY_CHOICES) is None
    assert "sekali" in choice_label_id(PermissionChoice.ALLOW_ONCE).lower()


def test_telegram_keyboard_shapes_and_callback_limits():
    kb_priv = build_tool_confirm_keyboard("abc1234567", choices=PRIVATE_DATA_CHOICES)
    rows = kb_priv["inline_keyboard"]
    assert len(rows) == 2 and len(rows[0]) == 2 and len(rows[1]) == 2
    for row in rows:
        for btn in row:
            assert len(btn["callback_data"].encode("utf-8")) <= 64

    kb_bin = build_tool_confirm_keyboard("abc1234567", choices=BINARY_CHOICES)
    assert len(kb_bin["inline_keyboard"]) == 1
    assert kb_bin["inline_keyboard"][0][0]["callback_data"] == "confirm:abc1234567:once"

    kb_legacy = build_tool_confirm_keyboard("abc1234567")
    assert kb_legacy["inline_keyboard"][0][0]["callback_data"] == "confirm:abc1234567:allow"


def test_telegram_ui_confirm_returns_choice_and_timeout_none():
    ui = TelegramConversationUI()
    ui.set_confirm_handler(lambda tool, preview="", timeout=60.0, choices=None, reason="": PermissionChoice.ALLOW_SESSION)
    res = ui.confirm("history_search", "q=halo", choices=PRIVATE_DATA_CHOICES, reason="akses pribadi")
    assert res == PermissionChoice.ALLOW_SESSION

    ui.set_confirm_handler(lambda tool, preview="", timeout=60.0, choices=None, reason="": None)
    assert ui.confirm("trash_storage_file", "a.txt", choices=BINARY_CHOICES) is None


def test_web_chat_confirm_choice_and_timeout():
    ui = WebChatConversationUI()
    events = []
    orig_pub = ui._publish_locked

    def _spy(event):
        events.append(event)
        return orig_pub(event)

    ui._publish_locked = _spy

    def _resolver():
        import time
        for _ in range(50):
            cid = None
            with ui._lock:
                if ui._pending_confirms:
                    cid = next(iter(ui._pending_confirms))
            if cid is not None:
                ui.resolve_confirm(cid, True, choice="allow_session")
                return
            time.sleep(0.01)

    t = threading.Thread(target=_resolver)
    t.start()
    res = ui.confirm("history_search", "q=test", timeout=2.0, choices=PRIVATE_DATA_CHOICES, reason="data pribadi")
    t.join()
    assert res == PermissionChoice.ALLOW_SESSION
    req = next(e for e in events if e.get("type") == "confirm_request")
    assert req["choices"] == ["allow_once", "allow_session", "allow_provider", "deny"]
    assert req["reason"] == "data pribadi"

    assert ui.confirm("trash_storage_file", "x", timeout=0.12, choices=BINARY_CHOICES) is None
