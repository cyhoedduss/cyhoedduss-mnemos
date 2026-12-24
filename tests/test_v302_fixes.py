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
    # Pastikan cuplikan JSON tidak membocorkan isi panjang "content"
    assert ("X" * 20) not in preview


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

    app = object.__new__(NexusApplication)
    client = FakeClient()

    async def _run_inside_loop():
        # Memastikan pemanggilan dari event loop aktif tidak error dan tetap mengembalikan True
        return app._telegram_confirm_tool(client, 123, 42, "write_file", "name=uji.txt", timeout=5.0)

    assert asyncio.run(_run_inside_loop()) is True
    assert len(client.sent) == 1
    assert len(client.edited) == 1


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
