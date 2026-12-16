import asyncio
import json

from cyhoedduss.agent_tools import build_readonly_agent_registry
from cyhoedduss.models import ProviderResponse


def test_delegate_tasks_runs_writer_after_researcher(tmp_path) -> None:
    call_log: list[str] = []

    async def fake_send(req):
        sys_txt = req.system_instruction or ""
        if "penulis" in sys_txt.lower():
            call_log.append("penulis")
            assert "DATA_RISET_ANDROID_17" in req.message
            return ProviderResponse(
                content="Selesai menulis ringkasan.",
                model="test-model",
                provider="gemini",
            )
        call_log.append("riset")
        return ProviderResponse(
            content="DATA_RISET_ANDROID_17: Bubbles dan Real-time Threat Detection.",
            model="test-model",
            provider="gemini",
        )

    registry = build_readonly_agent_registry(
        selected_provider="gemini",
        selected_model="test-model",
        workspace_root=tmp_path,
        delegate_send_fn=fake_send,
        allow_delegate=True,
    )

    raw = asyncio.run(
        registry.get("delegate_tasks").handler(
            {
                "tasks": [
                    {"role": "penulis", "task": "Tulis ringkasan ke ringkasan.md"},
                    {"role": "riset", "task": "Cari fitur Android 17"},
                ]
            },
        )
    )
    data = json.loads(raw) if isinstance(raw, str) else raw
    assert call_log == ["riset", "penulis"]
    assert data["count"] == 2
    assert data["results"][0]["role"] == "penulis"
    assert data["results"][1]["role"] == "riset"
