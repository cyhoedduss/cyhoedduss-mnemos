import asyncio

import pytest

from cyhoedduss.errors import ProviderError
from cyhoedduss.models import ProviderRequest
from cyhoedduss.providers.deepseek_web import DeepSeekWebProviderAdapter


class FakeProcess:
    def __init__(self, output=b"Test response", returncode=0):
        self.output = output
        self.returncode = returncode
        self.input = None
        self.killed = False

    async def communicate(self, input=None):
        self.input = input
        return self.output, b""

    def kill(self):
        self.killed = True
        self.returncode = -9


def make_request(**kwargs):
    values = {"message": "Hello DeepSeek", "model": "deepseek-web"}
    values.update(kwargs)
    return ProviderRequest(**values)


def configure_fake_process(monkeypatch, process):
    monkeypatch.setattr(
        "cyhoedduss.providers.deepseek_web.shutil.which",
        lambda name: "/fake/" + name,
    )

    async def fake_create(*args, **kwargs):
        return process

    monkeypatch.setattr(
        "cyhoedduss.providers.deepseek_web.asyncio.create_subprocess_exec",
        fake_create,
    )


def test_adapter_passes_token_only_in_child_environment(monkeypatch):
    token = "fake-token-for-adapter-test"
    process = FakeProcess()
    captured = {}

    monkeypatch.setattr(
        "cyhoedduss.providers.deepseek_web.shutil.which",
        lambda name: "/fake/" + name,
    )

    async def fake_create(*args, **kwargs):
        captured["args"] = args
        captured["env"] = kwargs["env"]
        return process

    monkeypatch.setattr(
        "cyhoedduss.providers.deepseek_web.asyncio.create_subprocess_exec",
        fake_create,
    )

    response = asyncio.run(
        DeepSeekWebProviderAdapter().send_authenticated(
            make_request(), token
        )
    )

    assert response.content == "Test response"
    assert captured["env"]["DEEPSEEK_WEB_TOKEN"] == token
    assert captured["env"]["DEEPSEEK_WEB_SEARCH"] == "true"
    assert token not in repr(captured["args"])
    assert "--key" not in captured["args"]
    assert "-f" not in captured["args"]
    assert process.input == b"Hello DeepSeek"


def test_adapter_sends_only_user_message(monkeypatch):
    process = FakeProcess()
    configure_fake_process(monkeypatch, process)

    request = make_request(
        system_instruction="DO NOT SEND SYSTEM",
        persona_instruction="DO NOT SEND PERSONA",
    )

    asyncio.run(
        DeepSeekWebProviderAdapter().send_authenticated(
            request, "fake-token"
        )
    )

    assert process.input == b"Hello DeepSeek"
    assert b"DO NOT SEND" not in process.input


def test_adapter_rejects_nul_character_in_token(monkeypatch):
    monkeypatch.setattr(
        "cyhoedduss.providers.deepseek_web.shutil.which",
        lambda name: "/fake/" + name,
    )

    with pytest.raises(ProviderError):
        asyncio.run(
            DeepSeekWebProviderAdapter().send_authenticated(
                make_request(), "bad\x00token"
            )
        )


def test_adapter_rejects_missing_tgpt(monkeypatch):
    monkeypatch.setattr(
        "cyhoedduss.providers.deepseek_web.shutil.which",
        lambda name: None,
    )
    with pytest.raises(ProviderError, match="tgpt"):
        asyncio.run(
            DeepSeekWebProviderAdapter().send_authenticated(
                make_request(), "fake-token"
            )
        )


def test_adapter_rejects_missing_javascript_runtime(monkeypatch):
    monkeypatch.setattr(
        "cyhoedduss.providers.deepseek_web.shutil.which",
        lambda name: "/fake/tgpt" if name == "tgpt" else None,
    )
    with pytest.raises(ProviderError, match="runtime"):
        asyncio.run(
            DeepSeekWebProviderAdapter().send_authenticated(
                make_request(), "fake-token"
            )
        )


def test_adapter_rejects_nonzero_process_exit(monkeypatch):
    configure_fake_process(monkeypatch, FakeProcess(returncode=1))
    with pytest.raises(ProviderError):
        asyncio.run(
            DeepSeekWebProviderAdapter().send_authenticated(
                make_request(), "fake-token"
            )
        )


def test_adapter_rejects_empty_response(monkeypatch):
    configure_fake_process(monkeypatch, FakeProcess(output=b""))
    with pytest.raises(ProviderError, match="kosong"):
        asyncio.run(
            DeepSeekWebProviderAdapter().send_authenticated(
                make_request(), "fake-token"
            )
        )


def test_unauthenticated_send_is_rejected():
    with pytest.raises(ProviderError):
        asyncio.run(
            DeepSeekWebProviderAdapter().send(make_request())
        )
