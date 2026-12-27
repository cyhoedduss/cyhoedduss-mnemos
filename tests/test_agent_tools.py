import asyncio
from pathlib import Path
import tempfile

from cyhoedduss.agent_loop import AgentLoopRunner
from cyhoedduss.agent_tools import build_readonly_agent_registry
from cyhoedduss.app import NexusApplication
from cyhoedduss.config import ConfigManager
from cyhoedduss.core import CoreEngine
from cyhoedduss.models import ProviderResponse
from cyhoedduss.storage.database import SQLiteDatabase
from cyhoedduss.vault_session import VaultSessionManager
from cyhoedduss_smart_memory.engine import SmartMemory


def test_workspace_tools_block_sensitive_and_traversal(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_workspace_tools_block_sensitive_and_traversal(Path(td))

    (tmp_path / "README.md").write_text("Halo\nDunia", encoding="utf-8")
    (tmp_path / "vault.json").write_text("secret", encoding="utf-8")
    (tmp_path / ".env").write_text("API_KEY=123", encoding="utf-8")
    (tmp_path / "data.db").write_text("sqlite", encoding="utf-8")

    reg = build_readonly_agent_registry(workspace_root=tmp_path)
    runner = AgentLoopRunner(lambda _r: None, reg)

    files = reg.get("list_workspace_files").handler({})
    assert "README.md" in files
    assert "vault.json" not in files
    assert ".env" not in files
    assert "data.db" not in files

    content = reg.get("read_workspace_file").handler({"path": "README.md"})
    assert "1: Halo" in content
    assert "2: Dunia" in content

    err_trav = asyncio.run(runner._execute_tool("read_workspace_file", {"path": "../etc/passwd"}))
    assert "TOOL_ERROR" in err_trav
    err_vault = asyncio.run(runner._execute_tool("read_workspace_file", {"path": "vault.json"}))
    assert "TOOL_ERROR" in err_vault
    err_env = asyncio.run(runner._execute_tool("read_workspace_file", {"path": ".env"}))
    assert "TOOL_ERROR" in err_env


def test_memory_history_and_web_tools(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_memory_history_and_web_tools(Path(td))

    phrase = "correct horse battery staple"
    vault = VaultSessionManager(tmp_path / "vault.json")
    vault.initialize(phrase, phrase)
    engine = CoreEngine(vault_session_manager=vault)
    sm = SmartMemory(tmp_path / "sm.db", phrase)
    c = sm.propose_memory("Saya suka coding Python di Termux", category="preference")
    sm.approve_memory(c.candidate_id)

    class FakeSearchClient:
        async def search(self, query):
            return f"Hasil untuk {query}", (("Contoh", "https://example.com/a"),)

        async def fetch_page(self, url):
            return "Judul Halaman", f"Isi dari {url}"

    sources = []
    reg = build_readonly_agent_registry(
        selected_provider="echo",
        selected_model="m1",
        vault=vault,
        smart_memory=sm,
        permission_manager=engine.permission_manager,
        sources_out=sources,
        search_client_factory=FakeSearchClient,
    )

    denied = reg.get("memory_search").handler({"query": "Python"})
    assert "belum diaktifkan" in denied

    engine.permission_manager.set_permission("echo", "memory", True)
    allowed = reg.get("memory_search").handler({"query": "Python"})
    assert isinstance(allowed, list) and "Python" in allowed[0]["content"]

    ws_out = asyncio.run(reg.get("web_search").handler({"query": "Termux"}))
    assert "Hasil untuk Termux" in ws_out
    url_out = asyncio.run(reg.get("read_url").handler({"url": "https://example.com/b"}))
    assert "Judul Halaman" in url_out
    assert ("Contoh", "https://example.com/a") in sources
    assert ("Judul Halaman", "https://example.com/b") in sources


def test_app_agent_history_search_tool_end_to_end(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_app_agent_history_search_tool_end_to_end(Path(td))

    class HistoryLoopAdapter:
        provider_id = "echo_hist"
        requires_credentials = False

        def __init__(self):
            self.calls = 0

        async def send(self, request):
            self.calls += 1
            if "port 9090" in request.message and self.calls == 1:
                return ProviderResponse(
                    provider="echo_hist",
                    model=request.model,
                    content="Catat port 9090.",
                )
            if self.calls == 2:
                return ProviderResponse(
                    provider="echo_hist",
                    model=request.model,
                    content='{"tool_call": {"name": "history_search", "arguments": {"query": "9090"}}}',
                )
            assert "9090" in request.message
            return ProviderResponse(
                provider="echo_hist",
                model=request.model,
                content="Ditemukan di riwayat: port 9090.",
            )

    phrase = "correct horse battery staple"
    vault = VaultSessionManager(tmp_path / "vault.json")
    vault.initialize(phrase, phrase)
    engine = CoreEngine(vault_session_manager=vault)
    adapter = HistoryLoopAdapter()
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
    app.handle_line("/provider select echo_hist")
    app.handle_line("/model select m1")
    app.handle_line("Server jalan di port 9090")

    app.handle_line("/agent on")
    output.clear()
    app.handle_line("Cari port server lama")
    assert any("Menjalankan tool: history_search" in line for line in output)
    assert any("Ditemukan di riwayat: port 9090." in line for line in output)


def test_select_tools_uses_word_boundaries():
    from cyhoedduss.agent_tools import _WORKSPACE_SYSTEM_TOOLS, select_tools_for_prompt

    tools = select_tools_for_prompt("Jelaskan program report digital secara singkat")
    assert tools is not None
    assert not (_WORKSPACE_SYSTEM_TOOLS & tools)

    tools_real = select_tools_for_prompt("Cek penggunaan ram dan status git")
    assert tools_real is not None
    assert bool(_WORKSPACE_SYSTEM_TOOLS & tools_real)

    tools_affix = select_tools_for_prompt("cari di foldernya lalu baca dokumennya")
    assert tools_affix is not None
    assert "list_storage_files" in tools_affix
    assert "read_storage_file" in tools_affix

    tools_perform = select_tools_for_prompt("perform quick check")
    assert tools_perform is not None
    assert "trash_storage_file" not in tools_perform


def test_delegate_task_respects_subagent_timeout():
    import asyncio
    from cyhoedduss.agent_tools import build_readonly_agent_registry

    async def slow_send(_req):
        await asyncio.sleep(0.3)
        raise AssertionError("seharusnya timeout")

    reg = build_readonly_agent_registry(
        selected_provider="echo",
        selected_model="m1",
        delegate_send_fn=slow_send,
        subagent_timeout_sec=0.05,
    )
    res = asyncio.run(reg.get("delegate_task").handler({"task": "tugas lambat"}))
    assert "timeout" in str(res).lower()
