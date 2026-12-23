"""Regression tests for v3.0.0 token efficiency optimizations (Waves 1-3)."""

import asyncio

from cyhoedduss.agent_loop import AgentLoopRunner, ToolRegistry, ToolSpec, parse_tool_calls
from cyhoedduss.agent_tools import build_readonly_agent_registry
from cyhoedduss.context_compression import _summarize_research_result, compact_tool_working_message
from cyhoedduss.models import NativeToolCall, ProviderRequest, ProviderResponse
from cyhoedduss.providers.profiles import get_provider_profile
from cyhoedduss.providers.transport import _parse_gemini_retry_delay


def test_provider_profiles_and_dynamic_switch():
    assert get_provider_profile("groq").max_working_chars == 8_000
    assert get_provider_profile("groq").max_parallel_subagents == 1
    assert get_provider_profile("cloudflare").preflight_token_limit == 6_000
    assert get_provider_profile("gemini").max_parallel_subagents == 4
    async def dummy(req): return ProviderResponse(provider="groq", model="m", content="ok")
    r = AgentLoopRunner(send_fn=dummy, registry=ToolRegistry(), max_working_chars=24_000)
    r.apply_provider_profile("groq")
    assert r.max_working_chars == 8_000 and r.tool_output_limits.get("web_search") == 1_800
    r.apply_provider_profile("gemini")
    assert isinstance(r.tool_output_limits, dict) and r.max_working_chars == 24_000


def test_b4_compact_working_message_hard_ceiling():
    orig = ("A" * 6_000) + " PERTANYAAN_AKHIR " + ("B" * 6_000)
    out = compact_tool_working_message(orig, [("web_search", '{"q":"lama"}', "Y" * 1_500), ("web_search", '{"q":"baru"}', "HASIL_TERBARU_" + ("X" * 1_786))], max_chars=8_000)
    assert len(out) <= 8_000 and "HASIL_TERBARU_" in out


def test_b5_preflight_token_limit_without_thought_signature():
    seen = []
    async def cap(req):
        seen.append(len(req.message))
        return ProviderResponse(provider="groq", model="m", content="ok")
    reg = ToolRegistry()
    reg.register(ToolSpec(name="ping", description="ping", parameters={"type": "object", "properties": {}}, handler=lambda a: "pong"))
    asyncio.run(AgentLoopRunner(send_fn=cap, registry=reg, supports_native_tools=True, max_working_chars=24_000, preflight_token_limit=1_200).run(ProviderRequest(message="M" * 20_000, model="m")))
    assert seen and seen[0] < 10_000


def test_gemini_retry_delay_parser():
    assert _parse_gemini_retry_delay({"details": [{"retryDelay": "34s"}]}) == 34.0
    assert _parse_gemini_retry_delay({"details": [{"retryDelay": "1.5s"}]}) == 1.5
    assert _parse_gemini_retry_delay({"details": [{"retryDelay": {"seconds": 12, "nanos": 500_000_000}}]}) == 12.5
    assert _parse_gemini_retry_delay({"details": [{"retryDelay": "invalid"}]}) is None


def test_research_summary_preserves_numbers_and_url():
    s = _summarize_research_result("Pengantar panjang tanpa angka di awal. Laporan 2026 mencatat efisiensi naik 42% di v3.0.0. Detail https://example.com/report-2026 " + ("teks " * 100), max_len=320)
    assert "42%" in s and "https://example.com/report-2026" in s


def test_shared_tool_cache_and_invalidation():
    calls, cache, reg = {"web": 0, "file": 0}, {}, ToolRegistry()
    reg.register(ToolSpec(name="web_search", description="w", parameters={"type": "object", "properties": {"query": {"type": "string"}}}, handler=lambda a: (calls.__setitem__("web", calls["web"] + 1) or f"web:{a['query']}")))
    reg.register(ToolSpec(name="read_storage_file", description="r", parameters={"type": "object", "properties": {"path": {"type": "string"}}}, handler=lambda a: (calls.__setitem__("file", calls["file"] + 1) or f"file:{calls['file']}")))
    reg.register(ToolSpec(name="write_storage_file", description="wr", parameters={"type": "object", "properties": {"path": {"type": "string"}}}, handler=lambda a: "ok"))
    async def _run():
        for _ in range(2):
            st = [ProviderResponse(provider="g", model="m", content="", tool_calls=(NativeToolCall("web_search", {"query": "q"}), NativeToolCall("read_storage_file", {"path": "a.txt"}))), ProviderResponse(provider="g", model="m", content="ok")]
            await AgentLoopRunner(send_fn=lambda r, s=st: asyncio.sleep(0, result=s.pop(0)), registry=reg, supports_native_tools=True, tool_cache=cache).run(ProviderRequest(message="hi", model="m"))
        assert calls["web"] == 1 and calls["file"] == 1
        st3 = [ProviderResponse(provider="g", model="m", content="", tool_calls=(NativeToolCall("write_storage_file", {"path": "a.txt"}),)), ProviderResponse(provider="g", model="m", content="ok")]
        await AgentLoopRunner(send_fn=lambda r: asyncio.sleep(0, result=st3.pop(0)), registry=reg, supports_native_tools=True, tool_cache=cache).run(ProviderRequest(message="hi", model="m"))
        assert any(k.startswith("web_search:") for k in cache) and not any(k.startswith("read_storage_file:") for k in cache)
    asyncio.run(_run())


def test_task_token_budget_stops_early():
    seen, reg = [], ToolRegistry()
    reg.register(ToolSpec(name="web_search", description="w", parameters={"type": "object", "properties": {"query": {"type": "string"}}}, handler=lambda a: "ok"))
    async def send_fn(req):
        seen.append(1)
        return ProviderResponse(provider="g", model="m", content="", usage={"total_tokens": 500}, tool_calls=(NativeToolCall("web_search", {"query": f"q{len(seen)}"}),))
    asyncio.run(AgentLoopRunner(send_fn=send_fn, registry=reg, supports_native_tools=True, max_steps=6, task_token_budget=900).run(ProviderRequest(message="hi", model="m")))
    assert len(seen) <= 3


def test_parse_tool_calls_multi_xml_and_json():
    assert [n for n, _ in parse_tool_calls('<tool_call>{"name": "get_current_time", "arguments": {}}</tool_call>\n<tool_call>{"name": "web_search", "arguments": {"query": "mnemos"}}</tool_call>')] == ["get_current_time", "web_search"]
    assert [n for n, _ in parse_tool_calls('{"tool_call": {"name": "web_search", "arguments": {"query": "a"}}}\n{"tool_call": {"name": "read_url", "arguments": {"url": "https://example.com"}}}')] == ["web_search", "read_url"]


def test_muat_tool_and_paged_read_url():
    reg = build_readonly_agent_registry(user_prompt="halo selamat pagi")
    assert reg.get("muat_tool") is not None and reg.get("get_system_status") is None
    assert "get_system_status" in reg.get("muat_tool").handler({"kategori": "sistem"})["loaded"]
    assert reg.get("get_system_status") is not None
    class FakeClient:
        async def fetch_page(self, url): return "Judul", ("Pembukaan. " * 200) + "TARGET_ANGKA 1850000. " + ("Penutup. " * 200)
    reg2 = build_readonly_agent_registry(search_client_factory=lambda: FakeClient(), user_prompt="cari web")
    out = asyncio.run(reg2.get("read_url").handler({"url": "https://example.com", "query": "TARGET_ANGKA", "max_chars": 1000}))
    assert "TARGET_ANGKA 1850000" in out and "offset=" in out
