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
