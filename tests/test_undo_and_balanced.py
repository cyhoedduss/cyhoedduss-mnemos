"""Tests for v3.6.0 Step 1: atomic /undo journal, auto-prune (50), and balanced mode."""

from __future__ import annotations

import json
import pytest

from cyhoedduss.errors import ValidationError
from cyhoedduss.permission_policy import (
    ApprovalTier,
    ContextTaintState,
    PermissionPolicy,
)
from cyhoedduss.storage.file_storage import FileStorageManager
from cyhoedduss.telegram_bot.client import build_undo_keyboard
from cyhoedduss.web_chat.conversation_ui import WebChatConversationUI


def _make_storage(tmp_path) -> FileStorageManager:
    root = tmp_path / "storage"
    root.mkdir(parents=True, exist_ok=True)
    return FileStorageManager(root_dir=root)


def test_undo_write_create_overwrite_append(tmp_path):
    st = _make_storage(tmp_path)

    r1 = st.write_for_agent("baru.txt", "halo dunia", mode="create")
    assert (st.root_dir / "baru.txt").read_text(encoding="utf-8") == "halo dunia"
    u1 = st.undo_last(expected_undo_id=r1["undo_id"])
    assert u1["undone"] is True
    assert not (st.root_dir / "baru.txt").exists()

    st.write_for_agent("catatan.md", "versi 1", mode="overwrite")
    r2 = st.write_for_agent("catatan.md", "versi 2", mode="overwrite")
    assert (st.root_dir / "catatan.md").read_text(encoding="utf-8") == "versi 2"
    u2 = st.undo_last(expected_undo_id=r2["undo_id"])
    assert u2["undone"] is True
    assert (st.root_dir / "catatan.md").read_text(encoding="utf-8") == "versi 1"

    r3 = st.write_for_agent("catatan.md", "\ntambahan", mode="append")
    assert "tambahan" in (st.root_dir / "catatan.md").read_text(encoding="utf-8")
    u3 = st.undo_last(expected_undo_id=r3["undo_id"])
    assert u3["undone"] is True
    assert (st.root_dir / "catatan.md").read_text(encoding="utf-8") == "versi 1"


def test_undo_edit_and_copy(tmp_path):
    st = _make_storage(tmp_path)
    st.write_for_agent("kode.py", "x = 1\ny = 2\n", mode="create")

    edit_res = st.edit_for_agent("kode.py", "x = 1", "x = 99")
    assert "x = 99" in (st.root_dir / "kode.py").read_text(encoding="utf-8")
    u_edit = st.undo_last(expected_undo_id=edit_res["undo_id"])
    assert u_edit["undone"] is True
    assert (st.root_dir / "kode.py").read_text(encoding="utf-8") == "x = 1\ny = 2\n"

    copy_res = st.copy_file("kode.py", "kode_salinan.py")
    assert (st.root_dir / "kode_salinan.py").exists()
    u_copy = st.undo_last(expected_undo_id=copy_res["undo_id"])
    assert u_copy["undone"] is True
    assert not (st.root_dir / "kode_salinan.py").exists()
    assert (st.root_dir / "kode.py").exists()


def test_undo_create_dir_safe_behavior(tmp_path):
    st = _make_storage(tmp_path)
    res = st.create_dir("folder_baru")
    assert (st.root_dir / "folder_baru").is_dir()

    res_dup = st.create_dir("folder_baru")
    assert "undo_id" not in res_dup

    (st.root_dir / "folder_baru" / "manual.txt").write_text("penting", encoding="utf-8")
    with pytest.raises(ValidationError, match="sudah berisi file"):
        st.undo_last(expected_undo_id=res["undo_id"])
    assert (st.root_dir / "folder_baru" / "manual.txt").exists()

    (st.root_dir / "folder_baru" / "manual.txt").unlink()
    u = st.undo_last(expected_undo_id=res["undo_id"])
    assert u["undone"] is True
    assert not (st.root_dir / "folder_baru").exists()


def test_undo_rejects_manual_modification(tmp_path):
    st = _make_storage(tmp_path)
    st.write_for_agent("notes.txt", "awal", mode="create")
    st.write_for_agent("notes.txt", "dari agent", mode="overwrite")
    (st.root_dir / "notes.txt").write_text("diedit manual", encoding="utf-8")

    with pytest.raises(ValidationError, match="diubah secara manual"):
        st.undo_last()
    assert (st.root_dir / "notes.txt").read_text(encoding="utf-8") == "diedit manual"


def test_undo_idempotent_stale_check(tmp_path):
    st = _make_storage(tmp_path)
    res = st.write_for_agent("satu.txt", "abc", mode="create")
    assert st.undo_last(expected_undo_id=res["undo_id"])["undone"] is True
    second = st.undo_last(expected_undo_id=res["undo_id"])
    assert second["undone"] is False
    assert second["status"] in ("empty", "stale")

    st.write_for_agent("dua.txt", "def", mode="create")
    stale = st.undo_last(expected_undo_id=res["undo_id"])
    assert stale["undone"] is False
    assert stale["status"] == "stale"


def test_undo_auto_prunes_beyond_50_and_cleans_trash(tmp_path):
    st = _make_storage(tmp_path)
    st.write_for_agent("counter.txt", "v0", mode="create")
    for i in range(1, 56):
        st.write_for_agent("counter.txt", f"v{i}", mode="overwrite")

    log_path = st.root_dir / st.TRASH_DIR_NAME / st.UNDO_LOG_FILENAME
    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 50

    entries = [json.loads(ln) for ln in lines]
    trash_dirs = [p.name for p in (st.root_dir / st.TRASH_DIR_NAME).iterdir() if p.is_dir()]
    kept_trash_ids = {e["trash_id"] for e in entries if e.get("trash_id")}
    assert set(trash_dirs) == kept_trash_ids


def test_balanced_mode_respects_taint_and_risky_tiers():
    taint = ContextTaintState()
    policy = PermissionPolicy(None, taint_state=taint, undo_ready=False)

    d_safe = policy.evaluate("write_storage_file")
    assert not d_safe.allowed and d_safe.requires_confirmation and d_safe.tier == ApprovalTier.REVERSIBLE

    policy.undo_ready = True
    d_bal = policy.evaluate("write_storage_file")
    assert d_bal.allowed and not d_bal.requires_confirmation and d_bal.scope == "auto_reversible"

    taint.mark_web()
    d_web = policy.evaluate("write_storage_file")
    assert not d_web.allowed and d_web.requires_confirmation and d_web.taint_escalated is True

    taint.reset_session()
    taint.mark_private_data()
    d_priv = policy.evaluate("edit_storage_file")
    assert not d_priv.allowed and d_priv.requires_confirmation and d_priv.taint_escalated is True

    taint.reset_session()
    for risky_tool in ("move_storage_file", "trash_storage_file", "run_storage_python"):
        d_risky = policy.evaluate(risky_tool)
        assert not d_risky.allowed and d_risky.requires_confirmation and d_risky.tier == ApprovalTier.RISKY


def test_telegram_and_web_undo_ui_helpers():
    kb = build_undo_keyboard("abc123def456")
    cb = kb["inline_keyboard"][0][0]["callback_data"]
    assert cb == "undo:abc123def456" and len(cb.encode("utf-8")) <= 64

    wui = WebChatConversationUI()
    wui.notify_undo_available({"undo_id": "u1", "action": "write_storage_file", "path": "a.txt"})
    events = wui.drain()
    assert any(e.get("type") == "undo_available" and e.get("undo_id") == "u1" for e in events)
    wui.set_undo_handler(lambda uid=None: {"undone": True, "status": "ok", "undo_id": uid})
    assert wui.run_undo("u1")["undone"] is True
