import asyncio
from pathlib import Path
import tempfile

from cyhoedduss.agent_loop import AgentLoopRunner, ToolRegistry, ToolSpec, parse_tool_call
from cyhoedduss.app import NexusApplication
from cyhoedduss.commands import CommandProcessor
from cyhoedduss.config import ConfigManager
from cyhoedduss.core import CoreEngine
from cyhoedduss.models import ProviderRequest, ProviderResponse
from cyhoedduss.storage.database import SQLiteDatabase
from cyhoedduss.vault_session import VaultSessionManager


def test_parse_tool_call_variants():
    assert parse_tool_call("Halo, ini jawaban biasa.") is None
    assert parse_tool_call('{"tool_call": {"name": "get_current_time", "arguments": {}}}') == (
        "get_current_time",
        {},
    )
    fenced = 'Sebentar saya cek:\n\x60\x60\x60json\n{"tool_call": {"name": "get_system_status", "arguments": {"verbose": true}}}\n\x60\x60\x60'
    assert parse_tool_call(fenced) == ("get_system_status", {"verbose": True})


def test_agent_loop_runner_multi_step_and_confirmation():
    registry = ToolRegistry()
    registry.register(ToolSpec(
        name="add_numbers",
        description="Menjumlahkan dua angka",
        parameters={"type": "object", "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}}},
        handler=lambda args: {"sum": args["a"] + args["b"]},
    ))
    registry.register(ToolSpec(
        name="danger_tool",
        description="Butuh konfirmasi",
        handler=lambda _args: "done",
        requires_confirmation=True,
    ))

    step = {"count": 0}

    async def fake_send(req: ProviderRequest) -> ProviderResponse:
        step["count"] += 1
        if step["count"] == 1:
            return ProviderResponse(
                provider="echo",
                model=req.model,
                content='{"tool_call": {"name": "add_numbers", "arguments": {"a": 3, "b": 4}}}',
            )
        if step["count"] == 2:
            assert '"sum": 7' in req.message
            return ProviderResponse(
                provider="echo",
                model=req.model,
                content='{"tool_call": {"name": "danger_tool", "arguments": {}}}',
            )
        assert "[TOOL_DENIED]" in req.message
        return ProviderResponse(
            provider="echo",
            model=req.model,
            content="Hasil penjumlahan adalah 7, namun danger_tool ditolak.",
        )

    executed = []
    runner = AgentLoopRunner(
        fake_send,
        registry,
        max_steps=4,
        confirm_fn=lambda spec, _args: False,
        on_tool_call=lambda name, _args: executed.append(name),
    )
    res = asyncio.run(runner.run(ProviderRequest(message="Hitung 3+4", model="m1")))
    assert "7" in res.content
    assert executed == ["add_numbers", "danger_tool"]


def test_agent_loop_max_steps_forces_final_answer():
    registry = ToolRegistry()
    registry.register(ToolSpec(
        name="ping",
        description="Ping",
        handler=lambda _args: "pong",
    ))
    seen_system = []

    async def always_tool(req: ProviderRequest) -> ProviderResponse:
        seen_system.append(req.system_instruction)
        if len(seen_system) <= 2:
            return ProviderResponse(
                provider="echo",
                model=req.model,
                content='{"tool_call": {"name": "ping", "arguments": {}}}',
            )
        return ProviderResponse(
            provider="echo",
            model=req.model,
            content="Jawaban final setelah batas langkah.",
        )

    runner = AgentLoopRunner(always_tool, registry, max_steps=2)
    res = asyncio.run(runner.run(ProviderRequest(message="Tes loop", model="m1")))
    assert res.content == "Jawaban final setelah batas langkah."
    assert len(seen_system) == 3
    assert seen_system[2] is None


def test_agent_commands_and_app_integration(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_agent_commands_and_app_integration(Path(td))

    cp = CommandProcessor()
    assert cp.parse("/agent").name == "agent"
    assert cp.parse("/agent on").args == ("on",)
    assert cp.parse("/agent off").args == ("off",)
    assert cp.parse("/agent status").args == ("status",)

    class LoopAdapter:
        provider_id = "loop_ai"
        requires_credentials = False

        def __init__(self):
            self.turns = 0

        async def send(self, request):
            self.turns += 1
            if self.turns == 1:
                return ProviderResponse(
                    provider="loop_ai",
                    model=request.model,
                    content='{"tool_call": {"name": "get_system_status", "arguments": {}}}',
                )
            assert "loop_ai" in request.message
            return ProviderResponse(
                provider="loop_ai",
                model=request.model,
                content="Status sistem sudah diperiksa.",
            )

    phrase = "correct horse battery staple"
    vault = VaultSessionManager(tmp_path / "vault.json")
    vault.initialize(phrase, phrase)
    engine = CoreEngine(vault_session_manager=vault)
    adapter = LoopAdapter()
    engine.register_provider(adapter)
    output = []
    app = NexusApplication(
        input_fn=lambda _: "",
        secret_fn=lambda _: "",
        output=output.append,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        database=SQLiteDatabase(tmp_path / "nexus.db"),
        color=False,
    )
    app.handle_line("/provider select loop_ai")
    app.handle_line("/model select m1")
    app.handle_line("/agent on")
    assert app._agent_enabled is True

    app.handle_line("Cek status sistem")
    assert adapter.turns == 2
    assert any("Menjalankan tool: get_system_status" in line for line in output)
    assert any("Status sistem sudah diperiksa." in line for line in output)

    app.handle_line("/agent off")
    assert app._agent_enabled is False

def test_agent_loop_per_tool_output_limits():
    reg = ToolRegistry()
    reg.register(ToolSpec(name="web_search", description="s", parameters={}, handler=lambda a: "W" * 5000))
    reg.register(ToolSpec(name="read_storage_file", description="r", parameters={}, handler=lambda a: "C" * 5000))

    async def noop_send(req):
        return ProviderResponse(provider="groq", model="openai/gpt-oss-20b", content="ok")

    runner_groq = AgentLoopRunner(
        send_fn=noop_send,
        registry=reg,
        max_tool_output_chars=4_000,
        max_working_chars=8_000,
        tool_output_limits={"web_search": 1_800, "read_url": 1_800},
    )
    out_ws = asyncio.run(runner_groq._execute_tool("web_search", {}))
    out_rs = asyncio.run(runner_groq._execute_tool("read_storage_file", {}))
    assert out_ws.startswith("W" * 1800) and out_ws.endswith("...[terpotong]")
    assert out_rs.startswith("C" * 4000) and out_rs.endswith("...[terpotong]")

    runner_default = AgentLoopRunner(send_fn=noop_send, registry=reg)
    out_ws_def = asyncio.run(runner_default._execute_tool("web_search", {}))
    assert len(out_ws_def) == 5000
