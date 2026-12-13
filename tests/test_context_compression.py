import asyncio
from pathlib import Path
import tempfile

from cyhoedduss.agent_loop import AgentLoopRunner, ToolRegistry, ToolSpec
from cyhoedduss.app import NexusApplication
from cyhoedduss.commands import CommandProcessor
from cyhoedduss.config import ConfigManager
from cyhoedduss.context_compression import (
    compact_tool_working_message,
    compress_history_context,
)
from cyhoedduss.core import CoreEngine
from cyhoedduss.models import ProviderRequest, ProviderResponse
from cyhoedduss.storage.database import SQLiteDatabase
from cyhoedduss.vault_session import VaultSessionManager


def test_compress_history_context_keeps_recent_and_summarizes_older():
    msgs = []
    for i in range(10):
        msgs.append({"role": "user", "content": f"Pesan user ke-{i}: " + ("detail " * 80)})
        msgs.append({"role": "assistant", "content": f"Jawaban AI ke-{i}: " + ("uraian " * 80)})

    res = compress_history_context(msgs, max_chars=4_000, keep_recent=4)
    assert res.total_messages == 20
    assert res.summarized_count > 0
    assert res.kept_recent_count == 4
    assert "[Ringkasan Percakapan Awal]" in res.rendered
    assert "Pesan user ke-0" in res.rendered
    assert "Jawaban AI ke-9" in res.rendered
    assert res.compressed_chars <= 4_000
    assert res.saved_percent > 50


def test_compact_tool_working_message_preserves_original_and_latest():
    steps = [
        ("web_search", '{"query": "a"}', "Hasil langkah pertama " + ("X" * 5000)),
        ("read_url", '{"url": "b"}', "Hasil langkah kedua " + ("Y" * 5000)),
        ("get_system_status", "{}", "Hasil terbaru yang harus utuh"),
    ]
    out = compact_tool_working_message("Pertanyaan asli pengguna", steps, max_chars=3_000)
    assert out.startswith("Pertanyaan asli pengguna")
    assert "[Ringkasan tool sebelumnya: web_search" in out
    assert "Hasil terbaru yang harus utuh" in out
    assert len(out) <= 3_000


def test_agent_loop_uses_tool_compaction():
    registry = ToolRegistry()
    registry.register(ToolSpec(
        name="big_tool",
        description="Return big text",
        handler=lambda args: f"step-{args['i']}-" + ("Z" * 5000),
    ))
    seen_msgs = []
    step = {"n": 0}

    async def fake_send(req: ProviderRequest) -> ProviderResponse:
        step["n"] += 1
        seen_msgs.append(req.message)
        if step["n"] <= 5:
            return ProviderResponse(
                provider="echo",
                model=req.model,
                content=f'{{"tool_call": {{"name": "big_tool", "arguments": {{"i": {step["n"]}}}}}}}',
            )
        return ProviderResponse(provider="echo", model=req.model, content="Selesai.")

    runner = AgentLoopRunner(fake_send, registry, max_steps=6)
    res = asyncio.run(runner.run(ProviderRequest(message="PERTANYAAN_UTAMA_USER", model="m1")))
    assert res.content == "Selesai."
    assert all(m.startswith("PERTANYAAN_UTAMA_USER") for m in seen_msgs)


def test_compact_command_and_app_history_compression(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_compact_command_and_app_history_compression(Path(td))

    cp = CommandProcessor()
    assert cp.parse("/compact").name == "compact"

    class EchoAdapter:
        provider_id = "echo_c"
        requires_credentials = False

        def __init__(self):
            self.last_prompt = ""

        async def send(self, request):
            self.last_prompt = request.message
            return ProviderResponse(
                provider="echo_c",
                model=request.model,
                content="OK: " + ("panjang " * 120),
            )

    phrase = "correct horse battery staple"
    vault = VaultSessionManager(tmp_path / "vault.json")
    vault.initialize(phrase, phrase)
    engine = CoreEngine(vault_session_manager=vault)
    adapter = EchoAdapter()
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
    app.handle_line("/provider select echo_c")
    app.handle_line("/model select m1")
    for idx in range(12):
        app.handle_line(f"Topik {idx}: " + ("uraian " * 100))

    output.clear()
    app.handle_line("/compact")
    rendered = "\n".join(output)
    assert "Statistik Kompresi Konteks" in rendered
    assert "hemat" in rendered
