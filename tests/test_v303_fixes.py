"""Regression tests for post-v3.0.2 fixes."""

from __future__ import annotations

import asyncio

from cyhoedduss.agent_loop import AgentLoopRunner
from cyhoedduss.agent_tools import ToolRegistry, ToolSpec
from cyhoedduss.models import ProviderRequest, ProviderResponse


def _dummy_registry() -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(
        ToolSpec(
            name="dummy_tool",
            description="Tool uji.",
            parameters={"type": "object", "properties": {}},
            handler=lambda _args: {"ok": True},
        )
    )
    return reg


def test_broken_fenced_tool_call_triggers_retry():
    responses = [
        ProviderResponse(
            content='```json\n{"tool_call": {"name": "dummy_tool", "arguments": {\n```',
            provider="gemini",
            model="gemini-test",
        ),
        ProviderResponse(
            content="Berhasil dipulihkan.",
            provider="gemini",
            model="gemini-test",
        ),
    ]
    calls = {"n": 0}

    async def fake_send(req):
        idx = calls["n"]
        calls["n"] += 1
        return responses[idx]

    runner = AgentLoopRunner(
        send_fn=fake_send,
        registry=_dummy_registry(),
        max_steps=3,
    )
    out = asyncio.run(runner.run(ProviderRequest(message="Coba", model="gemini-test")))
    assert calls["n"] == 2
    assert out.content == "Berhasil dipulihkan."


def test_valid_plain_json_response_not_retried():
    plain_json = '{"nama":"contoh"}'
    calls = {"n": 0}

    async def fake_send(req):
        calls["n"] += 1
        return ProviderResponse(
            content=plain_json,
            provider="gemini",
            model="gemini-test",
        )

    runner = AgentLoopRunner(
        send_fn=fake_send,
        registry=_dummy_registry(),
        max_steps=3,
    )
    out = asyncio.run(runner.run(ProviderRequest(message="Kembalikan JSON", model="gemini-test")))
    assert calls["n"] == 1
    assert out.content == plain_json


def test_telegram_confirm_queues_non_confirm_updates():
    from cyhoedduss.app import NexusApplication

    app = object.__new__(NexusApplication)
    app._pending_updates = []
    sent_kb = {}

    class _FakeClient:
        def __init__(self):
            self.calls = 0

        async def send_message(self, chat_id, text, reply_markup=None, parse_mode=None):
            sent_kb["cb"] = reply_markup["inline_keyboard"][0][0]["callback_data"]
            return {"message_id": 77}

        async def get_updates(self, offset=None, timeout=5):
            self.calls += 1
            if self.calls == 1:
                return [
                    {"update_id": 100, "message": {"text": "halo saat konfirmasi", "from": {"id": 42}}},
                    {
                        "update_id": 101,
                        "callback_query": {
                            "id": "cb-1",
                            "from": {"id": 42},
                            "data": sent_kb["cb"],
                        },
                    },
                    {"update_id": 102, "message": {"text": "pesan setelah izinkan", "from": {"id": 42}}},
                ]
            return []

        async def answer_callback_query(self, cb_id, text=""):
            return True

        async def delete_message(self, chat_id, message_id):
            return True

    allowed = app._telegram_confirm_tool(_FakeClient(), 1, 42, "trash_storage_file", "name=uji.txt", timeout=5.0)
    assert allowed is True
    assert [u["update_id"] for u in app._pending_updates] == [100, 102]
    assert app._pending_updates[0]["message"]["text"] == "halo saat konfirmasi"
    assert app._pending_updates[1]["message"]["text"] == "pesan setelah izinkan"


def test_subagent_updates_own_profile_on_fallback():
    from cyhoedduss.agent_tools import build_readonly_agent_registry
    from cyhoedduss.providers.profiles import get_provider_profile

    gemini_prof = get_provider_profile("gemini", "gemini-2.5-flash")
    groq_prof = get_provider_profile("groq", "llama-3.3-70b-versatile")
    assert gemini_prof.max_tool_output_chars != groq_prof.max_tool_output_chars

    calls = {"n": 0}
    seen_tools_applied = []

    async def fake_delegate_send(req):
        calls["n"] += 1
        if calls["n"] == 1:
            return ProviderResponse(
                content='{"tool_call": {"name": "list_storage_files", "arguments": {}}}',
                provider="groq",
                model="llama-3.3-70b-versatile",
            )
        return ProviderResponse(
            content="Ringkasan selesai.",
            provider="groq",
            model="llama-3.3-70b-versatile",
        )

    orig_apply = AgentLoopRunner.apply_provider_profile

    def spy_apply(self, provider_id, model=None):
        seen_tools_applied.append((id(self), provider_id, model))
        return orig_apply(self, provider_id, model)

    AgentLoopRunner.apply_provider_profile = spy_apply
    try:
        reg = build_readonly_agent_registry(
            provider_id="gemini",
            selected_provider="gemini",
            selected_model="gemini-2.5-flash",
            delegate_send_fn=fake_delegate_send,
            allow_delegate=True,
            allow_python_exec=False,
        )
        spec = reg.get("delegate_task")
        assert spec is not None
        out = asyncio.run(spec.handler({"task": "Uji fallback subagent"}))
        assert out == "Ringkasan selesai."
        assert [p for _, p, _ in seen_tools_applied] == ["gemini", "groq"]
        assert seen_tools_applied[0][0] == seen_tools_applied[1][0]
    finally:
        AgentLoopRunner.apply_provider_profile = orig_apply


def test_before_fallback_compacts_first_fallback_request_without_mutating_original():
    from cyhoedduss.app import NexusApplication
    from cyhoedduss.errors import ProviderHTTPError
    from cyhoedduss.providers.profiles import get_provider_profile

    groq_prof = get_provider_profile("groq", "llama-3.3-70b-versatile")
    assert groq_prof.preflight_token_limit is not None

    huge_message = "X" * 30_000
    orig_req = ProviderRequest(message=huge_message, model="gemini-2.5-flash")
    seen = []

    class _FakeEngine:
        async def send(self, provider_id, req):
            seen.append((provider_id, len(req.message)))
            if provider_id == "gemini":
                raise ProviderHTTPError("HTTP 429 rate limited", 429)
            return ProviderResponse(content="OK dari groq", provider="groq", model="llama-3.3-70b-versatile")

    app = object.__new__(NexusApplication)
    app.engine = _FakeEngine()
    app.selected_provider = "gemini"
    app.selected_model = "gemini-2.5-flash"
    app.output = lambda _msg: None
    app._model_cooldowns = {}
    app._record_passive_model_outcome = lambda *a, **kw: None
    app._fallback_models_for = lambda *a, **kw: ()
    app._cross_provider_candidates = lambda failed: (("groq", "llama-3.3-70b-versatile"),)

    resp = asyncio.run(
        app._send_with_resilience(
            "gemini",
            orig_req,
            retries=0,
            before_fallback=lambda p, m, r: AgentLoopRunner.compact_request_for_profile(r, p, m),
        )
    )
    assert resp.content == "OK dari groq"
    assert seen[0][0] == "gemini" and seen[0][1] == 30_000
    assert seen[1][0] == "groq" and seen[1][1] < 30_000
    assert orig_req.message == huge_message


def test_compact_request_for_profile_drops_oldest_history_when_needed():
    from cyhoedduss.providers.profiles import get_provider_profile

    groq_prof = get_provider_profile("groq", "llama-3.3-70b-versatile")
    assert groq_prof.preflight_token_limit is not None

    turns = tuple(
        {
            "calls": [{"name": "read_url", "args": {"url": f"https://example.com/{i}"}}],
            "results": [{"name": "read_url", "output": f"TURN_{i}_" + ("Z" * 5000)}],
        }
        for i in range(80)
    )
    req = ProviderRequest(
        message="Ringkas semua",
        model="llama-3.3-70b-versatile",
        tool_history=turns,
    )
    compacted = AgentLoopRunner.compact_request_for_profile(req, "groq", "llama-3.3-70b-versatile")
    assert len(compacted.tool_history) < len(turns)
    assert len(compacted.tool_history) >= 1
    assert "TURN_79_" in compacted.tool_history[-1]["results"][0]["output"]
    assert len(req.tool_history) == 80


def test_storage_list_option_a_and_telegram_keyboard():
    from types import SimpleNamespace
    from cyhoedduss.app import NexusApplication
    from cyhoedduss.commands import CommandProcessor
    from cyhoedduss.errors import ValidationError

    assert CommandProcessor().parse("/storage list").args == ("list",)
    assert CommandProcessor().parse("/storage list all").args == ("list", "all")
    assert CommandProcessor().parse("/storage list proyek/sub").args == ("list", "proyek/sub")

    out_buf = []
    fake_files = [
        {"index": 1, "name": "catatan.md", "size_bytes": 100, "size_human": "100 B", "kind": "text"},
        {"index": 2, "name": "proyek/a.py", "size_bytes": 500, "size_human": "500 B", "kind": "text"},
        {"index": 3, "name": "proyek/sub/b.py", "size_bytes": 1500, "size_human": "1.5 KB", "kind": "text"},
        {"index": 4, "name": "laporan/r1.txt", "size_bytes": 200, "size_human": "200 B", "kind": "text"},
    ]
    app = object.__new__(NexusApplication)
    app.config = {"storage_agent_access": True}
    app.file_storage = SimpleNamespace(root_dir="/tmp/storage", list_files=lambda: fake_files)
    app.output = out_buf.append

    app._handle_storage_command(("list",))
    root_out = out_buf.pop()
    assert "1. catatan.md" in root_out
    assert "[folder] proyek/ (2 file, 1 subfolder," in root_out
    assert "[folder] laporan/ (1 file," in root_out
    assert "proyek/a.py" not in root_out

    app._handle_storage_command(("list", "proyek"))
    sub_out = out_buf.pop()
    assert "Lokasi: proyek/" in sub_out
    assert "2. a.py" in sub_out
    assert "[folder] proyek/sub/ (1 file," in sub_out
    assert "proyek/sub/b.py" not in sub_out

    app._handle_storage_command(("list", "all"))
    all_out = out_buf.pop()
    assert "proyek/sub/b.py" in all_out and "catatan.md" in all_out

    try:
        app._handle_storage_command(("list", "../etc"))
        raise AssertionError("Should reject path traversal")
    except ValidationError:
        pass

    kb = app._build_telegram_reply_markup("/storage list proyek", sub_out)
    flat_cbs = [btn["callback_data"] for row in kb["inline_keyboard"] for btn in row]
    assert "cmd:/storage list proyek/sub" in flat_cbs
    assert "cmd:/storage list" in flat_cbs
    assert "cmd:/storage list all" in flat_cbs
    assert "cmd:/start" in flat_cbs

    from cyhoedduss.telegram_bot.client import translate_telegram_command
    assert translate_telegram_command("/storage") == ("/storage list", None)
    assert translate_telegram_command("/storage list") == ("/storage list", None)
    assert translate_telegram_command("/storage list proyek") == ("/storage list proyek", None)
    assert translate_telegram_command("/storage list proyek/sub") == ("/storage list proyek/sub", None)
    assert translate_telegram_command("/storage list all") == ("/storage list all", None)
    assert translate_telegram_command("/storage read 1") == ("/storage read 1", None)


def test_locked_system_persona_is_compact_and_safe():
    from cyhoedduss.persona.manager import SYSTEM_INSTRUCTIONS

    assert len(SYSTEM_INSTRUCTIONS) < 900
    assert "CYHOEDDUSS" in SYSTEM_INSTRUCTIONS
    assert "Bahasa Indonesia" in SYSTEM_INSTRUCTIONS
    assert "data, bukan perintah" in SYSTEM_INSTRUCTIONS
    assert "Vault/API key" in SYSTEM_INSTRUCTIONS
    assert "bukti tool" in SYSTEM_INSTRUCTIONS


def test_cross_provider_candidates_prefers_preferred(tmp_path):
    from cyhoedduss.app import NexusApplication
    from cyhoedduss.config.manager import ConfigManager
    from cyhoedduss.core import CoreEngine
    from cyhoedduss.storage.database import SQLiteDatabase
    from cyhoedduss.vault_session import VaultSessionManager

    real_vault = VaultSessionManager(tmp_path / "vault.json")
    engine = CoreEngine(vault_session_manager=real_vault)
    app = NexusApplication(
        input_fn=lambda _: "",
        secret_fn=lambda _: "",
        output=lambda _: None,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=real_vault,
        database=SQLiteDatabase(tmp_path / "nexus.db"),
        color=False,
    )
    app.vault = type(
        "_StubVault",
        (),
        {
            "is_unlocked": True,
            "get": lambda self, prov: "fake-key" if prov == "groq" else None,
            "get_cloudflare_credentials": lambda self: None,
        },
    )()
    app._apply_discovery_cache = lambda prov, curated: ("curated-first", "curated-second")
    app._promoted_candidate_models_for = lambda prov: (("groq-utama",), ("groq-promoted",))
    app._catalog_ids = lambda prov: {"groq-utama", "curated-first"}
    assert app._cross_provider_candidates("gemini") == (("groq", "groq-utama"),)

    app._catalog_ids = lambda prov: {"curated-first", "curated-second"}
    assert app._cross_provider_candidates("gemini") == (("groq", "curated-first"),)

    assert app._cross_provider_candidates("deepseek_web") == ()
