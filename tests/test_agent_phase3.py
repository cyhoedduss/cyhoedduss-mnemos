import asyncio
from cyhoedduss.agent_loop import AgentLoopRunner, ToolRegistry, ToolSpec
from cyhoedduss.agent_tools import build_readonly_agent_registry
from cyhoedduss.models import ProviderRequest, ProviderResponse


def test_phase3_loop_breaker_and_deep_max_steps():
    calls = {"count": 0}
    registry = ToolRegistry()
    registry.register(ToolSpec(
        name="ping",
        description="ping",
        parameters={"type": "object", "properties": {"x": {"type": "string"}}},
        handler=lambda args: f"pong:{args.get('x')}",
    ))

    async def fake_send(req: ProviderRequest) -> ProviderResponse:
        calls["count"] += 1
        if calls["count"] <= 2:
            return ProviderResponse(content='{"tool_call": {"name": "ping", "arguments": {"x": "sama"}}}', provider="gemini", model=req.model)
        if "[LOOP_BREAKER]" in req.message:
            return ProviderResponse(content="Selesai karena loop breaker.", provider="gemini", model=req.model)
        return ProviderResponse(content="Selesai.", provider="gemini", model=req.model)

    runner = AgentLoopRunner(fake_send, registry, max_steps=12)
    resp = asyncio.run(runner.run(ProviderRequest(message="uji", model="m1")))
    assert "loop breaker" in resp.content.lower()


def test_phase3_parallel_delegate_tasks_isolated_and_resilient(tmp_path):
    async def fake_delegate_send(req: ProviderRequest) -> ProviderResponse:
        if "gagal" in req.message.lower():
            raise RuntimeError("Simulasi error subagent")
        return ProviderResponse(content="OK:" + req.message.splitlines()[0][:30], provider="gemini", model=req.model)

    registry = build_readonly_agent_registry(
        selected_provider="gemini",
        selected_model="gemini-3.1-flash-lite",
        workspace_root=tmp_path,
        delegate_send_fn=fake_delegate_send,
        allow_delegate=True,
    )
    spec = registry.get("delegate_tasks")
    assert spec is not None

    out = asyncio.run(spec.handler({
        "tasks": [
            {"role": "riset", "task": "Cari info A"},
            {"role": "coder", "task": "Buat gagal simulasi"},
            {"role": "reviewer", "task": "Review B", "target_file": "review.md"},
        ]
    }))
    assert out["count"] == 3
    assert out["results"][0]["ok"] is True
    assert out["results"][1]["ok"] is False
    assert out["results"][2]["ok"] is True


def test_phase3_polish_subagent_log_timeout_and_conflict(tmp_path):
    logged = []

    async def slow_or_tool_send(req: ProviderRequest) -> ProviderResponse:
        if "lambat" in req.message.lower():
            await asyncio.sleep(0.5)
            return ProviderResponse(content="terlambat", provider="gemini", model=req.model)
        if "cek waktu" in req.message.lower() and "[TOOL_RESULT]" not in req.message:
            return ProviderResponse(
                content='{"tool_call": {"name": "get_current_time", "arguments": {}}}',
                provider="gemini",
                model=req.model,
            )
        return ProviderResponse(content="Selesai cepat", provider="gemini", model=req.model)

    registry = build_readonly_agent_registry(
        selected_provider="gemini",
        selected_model="gemini-3.1-flash-lite",
        workspace_root=tmp_path,
        delegate_send_fn=slow_or_tool_send,
        allow_delegate=True,
        on_tool_call=lambda name, args: logged.append(name),
        subagent_timeout_sec=0.08,
    )
    spec = registry.get("delegate_tasks")
    assert spec is not None

    # Duplicate target_file rejected cleanly
    conflict = asyncio.run(spec.handler({
        "tasks": [
            {"role": "a", "task": "t1", "target_file": "sama.md"},
            {"role": "b", "task": "t2", "target_file": "sama.md"},
        ]
    }))
    assert isinstance(conflict, str) and "Konflik target_file" in conflict

    # Timeout on 1 subagent does not block the other, and child tool call is logged with role prefix
    res = asyncio.run(spec.handler({
        "tasks": [
            {"role": "jam", "task": "Cek waktu sekarang"},
            {"role": "siput", "task": "Tugas lambat"},
        ]
    }))
    assert res["count"] == 2
    assert res["results"][0]["ok"] is True
    assert res["results"][1]["ok"] is False
    assert "timeout" in res["results"][1]["error"].lower()
    assert "[jam] get_current_time" in logged


def test_subagent_cannot_execute_python_and_no_unconfirmed_fallback(tmp_path):
    from cyhoedduss.storage.file_storage import FileStorageManager

    storage = FileStorageManager(root_dir=tmp_path / "storage")
    storage.ensure_ready()
    (storage.root_dir / "halo.py").write_text("print('jalan')\n", encoding="utf-8")

    # 1. Registry with allow_python_exec=False (subagent) must not expose run_storage_python
    sub_reg = build_readonly_agent_registry(
        selected_provider="gemini",
        selected_model="gemini-3.1-flash-lite",
        workspace_root=tmp_path,
        file_storage=storage,
        storage_access_checker=lambda: True,
        allow_delegate=False,
        allow_python_exec=False,
        request_python_exec_fn=None,
    )
    assert sub_reg.get("run_storage_python") is None

    # 2. Even if allow_python_exec=True, missing request_python_exec_fn must refuse execution
    main_no_cb = build_readonly_agent_registry(
        selected_provider="gemini",
        selected_model="gemini-3.1-flash-lite",
        workspace_root=tmp_path,
        file_storage=storage,
        storage_access_checker=lambda: True,
        allow_python_exec=True,
        request_python_exec_fn=None,
    )
    py_spec = main_no_cb.get("run_storage_python")
    assert py_spec is not None
    res = py_spec.handler({"script_path": "halo.py"})
    assert "ditolak" in str(res).lower()
