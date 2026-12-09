import asyncio

import pytest

from cyhoedduss.errors import ProviderError
from cyhoedduss.models import ProviderRequest
from cyhoedduss.providers.powerbrain import PowerBrainProviderAdapter


def test_powerbrain_sends_prompt_through_stdin_and_includes_persona(
    monkeypatch,
):
    captured = {}

    class FakeProcess:
        returncode = 0

        async def communicate(self, input=None):
            captured["stdin"] = input
            return b"PowerBrain response", None

    async def fake_create_subprocess_exec(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return FakeProcess()

    monkeypatch.setattr(
        "cyhoedduss.providers.powerbrain.shutil.which",
        lambda name: "/usr/bin/tgpt",
    )
    monkeypatch.setattr(
        asyncio, "create_subprocess_exec", fake_create_subprocess_exec
    )

    request = ProviderRequest(
        message="Hello PowerBrain",
        model="gpt-5",
        persona_instruction="Persona aktif NEXUS",
    )
    response = asyncio.run(PowerBrainProviderAdapter().send(request))

    assert response.provider == "powerbrain"
    assert response.model == "gpt-5"
    assert response.content == "PowerBrain response"
    prompt = captured["stdin"].decode("utf-8")
    assert "Persona aktif NEXUS" in prompt
    assert "Hello PowerBrain" in prompt
    assert "Hello PowerBrain" not in captured["args"]
    assert captured["kwargs"]["stdin"] == asyncio.subprocess.PIPE


def test_powerbrain_reports_missing_tgpt(monkeypatch):
    monkeypatch.setattr(
        "cyhoedduss.providers.powerbrain.shutil.which", lambda name: None
    )
    request = ProviderRequest(message="Hello", model="gpt-5")

    with pytest.raises(ProviderError, match="tgpt tidak ditemukan"):
        asyncio.run(PowerBrainProviderAdapter().send(request))


def test_powerbrain_rejects_unapproved_model():
    request = ProviderRequest(message="Hello", model="other-model")

    with pytest.raises(ProviderError, match="hanya mendukung model gpt-5"):
        asyncio.run(PowerBrainProviderAdapter().send(request))


def test_powerbrain_rejects_empty_response(monkeypatch):
    class FakeProcess:
        returncode = 0

        async def communicate(self, input=None):
            return b"   ", None

    async def fake_create_subprocess_exec(*args, **kwargs):
        return FakeProcess()

    monkeypatch.setattr(
        "cyhoedduss.providers.powerbrain.shutil.which",
        lambda name: "/usr/bin/tgpt",
    )
    monkeypatch.setattr(
        asyncio, "create_subprocess_exec", fake_create_subprocess_exec
    )

    request = ProviderRequest(message="Hello", model="gpt-5")
    with pytest.raises(ProviderError, match="respons kosong"):
        asyncio.run(PowerBrainProviderAdapter().send(request))


def test_powerbrain_reports_nonzero_tgpt_exit(monkeypatch):
    class FakeProcess:
        returncode = 1

        async def communicate(self, input=None):
            return b"", None

    async def fake_create_subprocess_exec(*args, **kwargs):
        return FakeProcess()

    monkeypatch.setattr(
        "cyhoedduss.providers.powerbrain.shutil.which",
        lambda name: "/usr/bin/tgpt",
    )
    monkeypatch.setattr(
        asyncio, "create_subprocess_exec", fake_create_subprocess_exec
    )

    request = ProviderRequest(message="Hello", model="gpt-5")
    with pytest.raises(ProviderError, match="Permintaan PowerBrain gagal"):
        asyncio.run(PowerBrainProviderAdapter().send(request))


def test_powerbrain_timeout_stops_process(monkeypatch):
    class FakeProcess:
        returncode = None
        stopped = False

        async def communicate(self, input=None):
            await asyncio.Event().wait()

        def terminate(self):
            self.stopped = True
            self.returncode = -15

        async def wait(self):
            return self.returncode

    process = FakeProcess()

    async def fake_create_subprocess_exec(*args, **kwargs):
        return process

    monkeypatch.setattr(
        "cyhoedduss.providers.powerbrain.shutil.which",
        lambda name: "/usr/bin/tgpt",
    )
    monkeypatch.setattr(
        asyncio, "create_subprocess_exec", fake_create_subprocess_exec
    )

    adapter = PowerBrainProviderAdapter()
    adapter.timeout_seconds = 0.01
    request = ProviderRequest(message="Hello", model="gpt-5")

    with pytest.raises(ProviderError, match="melewati batas waktu"):
        asyncio.run(adapter.send(request))

    assert process.stopped
