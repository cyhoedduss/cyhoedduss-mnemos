"""Regression tests for CYHOEDDUSS-MNEMOS v3.0.1 bugfixes."""

import asyncio
import threading
import time
import types

from cyhoedduss.agent_loop import AgentLoopRunner
from cyhoedduss.agent_tools import ToolRegistry, build_readonly_agent_registry
from cyhoedduss.app import NexusApplication
from cyhoedduss.providers.base import ProviderRequest, ProviderResponse
from cyhoedduss.providers.profiles import get_provider_profile
from cyhoedduss.telegram_bot.client import build_tool_confirm_keyboard
from cyhoedduss.telegram_bot.conversation_ui import (
    TelegramConversationUI,
    markdown_to_telegram_html,
)
from cyhoedduss.web_chat.conversation_ui import WebChatConversationUI


def test_id_d_confirm_preview_shows_file_and_size_first():
    spec = types.SimpleNamespace(name="write_storage_file")
    preview = NexusApplication._format_tool_confirm_preview(
        spec, {"path": "2.txt", "content": "baris 1\nbaris 2\n" + "x" * 300}
    )
    assert preview.startswith("path=2.txt | content=")
    assert "(3 baris)" in preview


def test_ui1_web_confirm_allow_deny_timeout():
    wui = WebChatConversationUI()
    for choice in (True, False):
        box = {}
        t = threading.Thread(
            target=lambda: box.setdefault(
                "ok", wui.confirm("write_storage_file", "p", timeout=3.0)
            )
        )
        t.start()
        ev = None
        for _ in range(30):
            reqs = [e for e in wui.drain() if e.get("type") == "confirm_request"]
            if reqs:
                ev = reqs[0]
                break
            time.sleep(0.02)
        assert ev is not None
        assert wui.resolve_confirm(ev["confirm_id"], choice) is True
        t.join(timeout=3.0)
        assert box["ok"] is choice
    assert wui.confirm("write_storage_file", "timeout", timeout=0.15) is False


def test_ui1_telegram_confirm_handler_and_keyboard():
    kb = build_tool_confirm_keyboard("abc123")
    buttons = kb["inline_keyboard"][0]
    assert buttons[0]["callback_data"] == "confirm:abc123:allow"
    assert buttons[1]["callback_data"] == "confirm:abc123:deny"

    tui = TelegramConversationUI()
    assert tui.confirm("write_storage_file", "p") is False
    tui.set_confirm_handler(lambda _t, _p, timeout=60.0: True)
    assert tui.confirm("write_storage_file", "p") is True


def test_ui2_run_cancellable_async_cancels_task():
    app = object.__new__(NexusApplication)
    wui = WebChatConversationUI()
    outcome = {}

    async def _slow():
        await asyncio.sleep(5.0)
        return "done"

    def _worker():
        try:
            app._run_cancellable_async(_slow(), ui=wui)
            outcome["res"] = "finished"
        except KeyboardInterrupt:
            outcome["res"] = "cancelled"

    t = threading.Thread(target=_worker)
    t.start()
    time.sleep(0.08)
    assert wui.request_cancel() is True
    t.join(timeout=2.0)
    assert not t.is_alive()
    assert outcome["res"] == "cancelled"
    assert wui.request_cancel() is False


def test_ui4_telegram_loop_survives_update_error():
    tg = object.__new__(NexusApplication)
    tg.running = True
    tg.config = {"telegram_allowed_user_id": 123}
    logs, calls = [], []
    tg.output = logs.append

    class _FakeClient:
        def __init__(self): self.polls = 0
        async def get_me(self): return {"username": "fakebot"}
        async def set_my_commands(self, _c): return None
        async def get_updates(self, offset=None, timeout=15):
            self.polls += 1
            return [{"update_id": 1}, {"update_id": 2}] if self.polls == 1 else []

    def _proc(_c, _u, _a, upd):
        calls.append(upd["update_id"])
        if upd["update_id"] == 1:
            raise RuntimeError("gagal kirim telegram")

    tg._process_telegram_update = _proc
    tg._run_telegram_chat(client=_FakeClient(), max_polls=2)
    assert calls == [1, 2]
    assert any("gagal kirim telegram" in str(x) for x in logs)


def test_id_b_url_cache_signature_is_case_sensitive():
    assert AgentLoopRunner._normalize_call_signature(
        "read_url", {"url": "https://Example.com/A"}
    ) != AgentLoopRunner._normalize_call_signature(
        "read_url", {"url": "https://Example.com/a"}
    )
    assert AgentLoopRunner._normalize_call_signature(
        "web_search", {"query": "Halo Dunia"}
    ) == AgentLoopRunner._normalize_call_signature(
        "web_search", {"query": "  halo   dunia "}
    )


def test_id_c_task_token_budget_in_profile_with_switch_baseline():
    assert get_provider_profile("groq").task_token_budget == 16_000
    assert get_provider_profile("cloudflare").task_token_budget == 28_000
    assert get_provider_profile("gemini").task_token_budget is None
    runner = AgentLoopRunner(send_fn=lambda _r: None, registry=ToolRegistry())
    runner._last_cumulative_tokens = 20_000
    runner.apply_provider_profile("groq")
    assert runner.task_token_budget == 16_000
    assert runner._budget_baseline_tokens == 20_000


def test_id_a_read_url_preserves_offset_marker_under_provider_limit():
    class _FS:
        async def fetch_page(self, _u): return "Judul", "A" * 5_000

    reg = build_readonly_agent_registry(search_client_factory=_FS)
    runner = AgentLoopRunner(
        send_fn=lambda _r: None, registry=reg,
        max_tool_output_chars=1_800, tool_output_limits={"read_url": 1_800},
    )
    out = asyncio.run(
        runner._execute_tool("read_url", {"url": "https://example.com/big", "max_chars": 4_000})
    )
    assert len(out) <= 1_800 and "offset=" in out and "...[terpotong]" not in out


def test_id_e_broken_tool_call_retries_once():
    class _FS:
        async def fetch_page(self, _u): return "Judul", "isi"

    reg = build_readonly_agent_registry(search_client_factory=_FS)
    calls = []

    async def _send(req):
        calls.append(req.message)
        if len(calls) == 1:
            return ProviderResponse(
                provider="groq", model="m",
                content='<tool_call>{"tool_call":{"name":"write_storage_file","arguments":{bad</tool_call>',
            )
        return ProviderResponse(provider="groq", model="m", content="Tidak ada perubahan file.")

    runner = AgentLoopRunner(send_fn=_send, registry=reg, max_steps=3, supports_native_tools=False)
    asyncio.run(runner.run(ProviderRequest(message="tulis file", model="m")))
    assert len(calls) == 2 and "JSON tool_call sebelumnya rusak" in calls[1]


def test_ui5_to_ui9_markdown_and_write_filters():
    assert "PH0" not in markdown_to_telegram_html("[`app.py`](https://example.com/a)")
    assert "<b>" not in markdown_to_telegram_html("__init__.py")
    assert "<i>" not in markdown_to_telegram_html("2 * 3 * 4")
    assert markdown_to_telegram_html("**tebal** dan *miring*") == "<b>tebal</b> dan <i>miring</i>"

    tui = TelegramConversationUI()
    tui.write(r"Cetak \n di Python")
    assert tui.drain_messages() == [r"Cetak \n di Python"]
    tui.write("Harga > 100 ribu")
    tui.write("groq > Halo partner")
    msg = tui.drain_messages()[0]
    assert "Harga > 100 ribu" in msg and "Halo partner" in msg and "groq >" not in msg
    tui.write("PERINGATAN: suhu tinggi")
    tui.write("Token: adalah satuan teks")
    tui.write("internal msg", internal=True)
    mt = tui.drain_messages()[0]
    assert "PERINGATAN: suhu tinggi" in mt and "Token: adalah satuan teks" in mt and "internal msg" not in mt

    wui = WebChatConversationUI()
    wui.write("PERINGATAN: batas harian")
    wui.write("Token: JWT expired")
    wui.write("internal msg", internal=True)
    assert [e["text"] for e in wui.drain() if e.get("type") == "output"] == [
        "PERINGATAN: batas harian",
        "Token: JWT expired",
    ]
