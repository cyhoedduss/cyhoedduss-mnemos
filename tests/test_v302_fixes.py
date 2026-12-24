import asyncio
import threading
import time
from types import SimpleNamespace

from cyhoedduss.app import NexusApplication
from cyhoedduss.web_chat.conversation_ui import WebChatConversationUI


def test_v302_format_tool_confirm_preview_real():
    preview = NexusApplication._format_tool_confirm_preview(
        SimpleNamespace(name="write_file"),
        {"name": "uji_live.txt", "content": "baris1\n" + ("X" * 300)},
    )
    assert "name=uji_live.txt" in preview
    assert "content=" in preview and "baris)" in preview
    # Pastikan cuplikan JSON tidak membocorkan isi panjang "content" atau menduplikasi "name"
    assert ("X" * 20) not in preview
    assert "{" not in preview
    # Untuk trash_storage_file dengan satu argumen name, tidak ada baris JSON duplikat
    trash_prev = NexusApplication._format_tool_confirm_preview(
        SimpleNamespace(name="trash_storage_file"),
        {"name": "uji_live.txt"},
    )
    assert trash_prev == "name=uji_live.txt"


def test_v302_web_request_cancel_denies_pending_confirms():
    ui = WebChatConversationUI() if "WebChatConversationUI" in globals() else None
    # Instansiasi langsung jika konstruktor butuh argumen minimal
    try:
        ui = WebChatConversationUI()
    except TypeError:
        ui = object.__new__(WebChatConversationUI)
        ui._lock = threading.Lock()
        ui._cancel_callback = None
        ui._pending_confirms = {}
    ev = threading.Event()
    ui._pending_confirms["cid123"] = {"event": ev, "allowed": True}
    cancelled = ui.request_cancel()
    assert cancelled is True
    assert ev.is_set() is True
    assert len(ui._pending_confirms) == 0


def test_v302_telegram_confirm_tool_inside_running_event_loop():
    class FakeClient:
        def __init__(self):
            self.sent = []
            self.edited = []
            self.deleted = []
            self._polled = False

        async def send_message(self, chat_id, text, reply_markup=None, parse_mode=None):
            cid = reply_markup["inline_keyboard"][0][0]["callback_data"].split(":")[1]
            self.sent.append((chat_id, text, cid))
            return {"message_id": 99}

        async def get_updates(self, offset=None, timeout=5):
            if self._polled:
                await asyncio.sleep(0.05)
                return []
            self._polled = True
            cid = self.sent[0][2]
            return [{
                "update_id": 1,
                "callback_query": {
                    "id": "cb1",
                    "from": {"id": 42},
                    "data": f"confirm:{cid}:allow",
                },
            }]

        async def answer_callback_query(self, cb_id, text=""):
            return True

        async def edit_message_text(self, chat_id, msg_id, text, reply_markup=None, parse_mode=None):
            self.edited.append((msg_id, text))

        async def delete_message(self, chat_id, msg_id):
            self.deleted.append((chat_id, msg_id))
            return True

    app = object.__new__(NexusApplication)
    client = FakeClient()

    async def _run_inside_loop():
        # Memastikan pemanggilan dari event loop aktif tidak error dan tetap mengembalikan True
        return app._telegram_confirm_tool(client, 123, 42, "write_file", "name=uji.txt", timeout=5.0)

    assert asyncio.run(_run_inside_loop()) is True
    assert len(client.sent) == 1
    # Pesan dikirim sebagai Markdown biasa (tanpa tag HTML mentah)
    assert "<b>" not in client.sent[0][1]
    assert "<code>" not in client.sent[0][1]
    assert "**Konfirmasi Tool:**" in client.sent[0][1]
    # Opsi 1: pesan tombol sementara dihapus setelah pengguna memutuskan
    assert client.deleted == [(123, 99)]
    assert len(client.edited) == 0


def test_v302_broken_tool_call_source_narrowed():
    from pathlib import Path
    src = Path("src/cyhoedduss/agent_loop.py").read_text(encoding="utf-8")
    assert '_stripped_tc = raw_txt.lstrip()' in src
    assert 'has_broken_tc = _stripped_tc.startswith("{") or _stripped_tc.lower().startswith("<tool_call")' in src


def test_v302_read_url_body_limit_before_query_window():
    from pathlib import Path
    src = Path("src/cyhoedduss/agent_tools.py").read_text(encoding="utf-8")
    idx_limit = src.find("body_limit = max(120, min(body_limit, output_limit - len(header) - marker_reserve))")
    idx_query = src.find("if query and offset == 0 and total_len > body_limit:")
    assert idx_limit != -1 and idx_query != -1
    assert idx_limit < idx_query


def test_v302_r1_preflight_trim_flag_on_small_budget():
    from pathlib import Path
    src = Path("src/cyhoedduss/agent_loop.py").read_text(encoding="utf-8")
    assert "self._preflight_trim_needed = bool(prof.task_token_budget is not None and prof.task_token_budget <= 20_000)" in src


def test_v302_r2_scheduler_passes_task_token_budget():
    from pathlib import Path
    src = Path("src/cyhoedduss/app.py").read_text(encoding="utf-8")
    assert "task_token_budget=sched_profile.task_token_budget," in src


def test_v302_r3_text_fallback_preserves_call_limit_detection():
    from pathlib import Path
    src = Path("src/cyhoedduss/agent_loop.py").read_text(encoding="utf-8")
    assert "parsed_list = parse_tool_calls(last_response.content, max_calls=self.max_calls_per_step + 1)" in src
def test_v302_muat_tool_signals_active_tools_and_idempotent():
    import tempfile
    from pathlib import Path
    from cyhoedduss.agent_tools import build_readonly_agent_registry
    from cyhoedduss.agent_loop import AgentLoopRunner
    from cyhoedduss.models import ProviderRequest, ProviderResponse

    with tempfile.TemporaryDirectory() as td:
        fs = SimpleNamespace(root_dir=Path(td))
        reg = build_readonly_agent_registry(
            file_storage=fs,
            storage_access_checker=lambda: True,
            user_prompt="cek dong",
        )
        assert "muat_tool" in reg._tools
        assert "trash_storage_file" not in reg._tools

        seen_tools = []
        seen_sys = []

        async def fake_send(req):
            seen_tools.append([t["name"] for t in req.tools])
            seen_sys.append(req.system_instruction or "")
            if len(seen_tools) == 1:
                return ProviderResponse(
                    content="",
                    provider="gemini",
                    model="gemini-2.5-flash",
                    tool_calls=(
                        SimpleNamespace(
                            name="muat_tool",
                            arguments={"kategori": "storage"},
                            call_id="c1",
                            thought_signature="sig1",
                        ),
                    ),
                )
            if len(seen_tools) == 2:
                return ProviderResponse(
                    content="",
                    provider="gemini",
                    model="gemini-2.5-flash",
                    tool_calls=(
                        SimpleNamespace(
                            name="muat_tool",
                            arguments={"kategori": "storage"},
                            call_id="c2",
                            thought_signature="sig2",
                        ),
                    ),
                )
            return ProviderResponse(content="selesai", provider="gemini", model="gemini-2.5-flash")

        runner = AgentLoopRunner(send_fn=fake_send, registry=reg, max_steps=4, supports_native_tools=True)
        resp = asyncio.run(runner.run(ProviderRequest(message="cek dong", model="gemini-2.5-flash")))
        assert resp.content == "selesai"
        assert "trash_storage_file" not in seen_tools[0]
        assert "trash_storage_file" in seen_tools[1]
        assert "[TOOL BARU AKTIF]" in seen_sys[1]
        assert "trash_storage_file" in seen_sys[1]
        assert "[TOOL BARU AKTIF]" not in seen_sys[2]

        reloaded = reg.get("muat_tool").handler({"kategori": "storage"})
        assert reloaded["status"] == "already_loaded"
        assert "trash_storage_file" in reloaded["active_in_category"]

        assert reg.get("write_storage_file").requires_confirmation is False
        assert reg.get("edit_storage_file").requires_confirmation is False
        assert reg.get("move_storage_file").requires_confirmation is True
        assert reg.get("trash_storage_file").requires_confirmation is True
def test_v302_telegram_ui_confirm_logs_decision_in_bubble():
    from cyhoedduss.telegram_bot.conversation_ui import TelegramConversationUI
    ui = TelegramConversationUI()
    ui.set_confirm_handler(lambda tool_name, preview="", timeout=60.0: True)
    assert ui.confirm("trash_storage_file", "name=1.txt") is True
    assert any("Konfirmasi 'trash_storage_file': Diizinkan" in m for m in ui._messages)
def test_v302_terminal_markdown_preserves_fenced_code_comments_and_backticks():
    from cyhoedduss.terminal_ui import CursesConversationUI
    assert CursesConversationUI._parse_markdown_spans("```python") == [("```python", "code")]
    assert CursesConversationUI._parse_markdown_spans("```") == [("```", "code")]
    spans = CursesConversationUI._parse_markdown_spans("# komentar python", in_code_block=True)
    assert spans == [("# komentar python", "code")]


def test_v302_hermes_markdown_preserves_code_comments():
    from pathlib import Path
    src = Path("src/cyhoedduss/hermes_terminal_ui.py").read_text(encoding="utf-8")
    assert 'if stripped.startswith("```"):' in src
    assert 'self._in_code_block = not bool(getattr(self, "_in_code_block", False))' in src
    assert 'if getattr(self, "_in_code_block", False):' in src
