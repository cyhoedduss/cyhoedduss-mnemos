import asyncio
import json

import httpx
import pytest

from cyhoedduss.app import NexusApplication
from cyhoedduss.config import ConfigManager
from cyhoedduss.errors import ConfigError, ValidationError
from cyhoedduss.models import ProviderResponse
from cyhoedduss.providers.base import ProviderAdapter
from cyhoedduss.telegram_bot import (
    DEFAULT_TELEGRAM_COMMANDS,
    TelegramBotClient,
    translate_telegram_command,
    TelegramBotError,
    TelegramConversationUI,
    split_telegram_message,
)
from cyhoedduss.vault_session import VaultSessionManager


class _EchoProvider(ProviderAdapter):
    provider_id = "powerbrain"
    requires_credentials = False

    async def send(self, request):
        return ProviderResponse(
            provider=self.provider_id,
            model=request.model,
            content=f"Echo: {request.message}",
        )


def _build_app(tmp_path, *, inputs=None, secrets=None):
    outputs = []
    input_iter = iter(inputs or [])
    secret_iter = iter(secrets or [])
    cfg = ConfigManager(tmp_path / "config.json")
    vault = VaultSessionManager(tmp_path / "vault.json")
    app = NexusApplication(
        input_fn=lambda prompt="": next(input_iter),
        secret_fn=lambda prompt="": next(secret_iter),
        output=outputs.append,
        config=cfg,
        vault=vault,
        color=False,
        database=None,
    )
    app.engine.provider_registry.unregister("powerbrain")
    app.engine.register_provider(_EchoProvider())
    return app, outputs


def test_split_telegram_message_splits_long_text():
    text = ("A" * 3500) + "\n\n" + ("B" * 3500)
    chunks = split_telegram_message(text, limit=4000)
    assert len(chunks) == 2
    assert chunks[0] == "A" * 3500
    assert chunks[1] == "B" * 3500


def test_telegram_conversation_ui_strips_ansi_and_buffers_stream():
    ui = TelegramConversationUI()
    assert ui.begin_stream("prefix ") is True
    ui.write_stream("\x1b[32mHalo ")
    ui.write_stream("dunia\x1b[0m")
    ui.finish_stream()
    ui.write("Waktu respons: 0.50 detik")
    ui.write("Sumber:\n- https://example.com")

    messages = ui.drain_messages()
    assert messages == ["Halo dunia\n\nSumber:\n- https://example.com"]
    assert ui.drain_messages() == []


def test_telegram_bot_client_rejects_invalid_token_and_calls_api():
    with pytest.raises(TelegramBotError):
        TelegramBotClient("bad-token")

    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        if request.url.path.endswith("/getMe"):
            return httpx.Response(
                200, json={"ok": True, "result": {"username": "cyho_bot"}}
            )
        if request.url.path.endswith("/getUpdates"):
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": [
                        {
                            "update_id": 10,
                            "message": {
                                "from": {"id": 12345},
                                "chat": {"id": 12345},
                                "text": "Hai",
                            },
                        }
                    ],
                },
            )
        if request.url.path.endswith("/sendMessage"):
            body = json.loads(request.content.decode("utf-8"))
            return httpx.Response(
                200,
                json={"ok": True, "result": {"text": body["text"]}},
            )
        return httpx.Response(404, json={"ok": False})

    client = TelegramBotClient(
        "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef",
        transport=httpx.MockTransport(handler),
    )

    me = asyncio.run(client.get_me())
    updates = asyncio.run(client.get_updates())
    sent = asyncio.run(client.send_message(12345, "Balasan tes"))

    assert me["username"] == "cyho_bot"
    assert len(updates) == 1
    assert sent[0]["text"] == "Balasan tes"
    assert any(path.endswith("/getMe") for _, path in calls)


def test_config_manager_supports_telegram_ui_and_user_id(tmp_path):
    manager = ConfigManager(tmp_path / "config.json")
    manager.update(conversation_ui="telegram", telegram_allowed_user_id=987654)
    loaded = ConfigManager(tmp_path / "config.json").load()
    assert loaded["conversation_ui"] == "telegram"
    assert loaded["telegram_allowed_user_id"] == 987654

    with pytest.raises(ConfigError):
        manager.update(telegram_allowed_user_id=True)
    with pytest.raises(ConfigError):
        manager.update(telegram_allowed_user_id=-5)


def test_menu_conversation_ui_selects_and_configures_telegram(tmp_path):
    app, outputs = _build_app(
        tmp_path,
        inputs=["4", ""],
    )
    app._menu_conversation_ui()
    assert app.config.get("conversation_ui") == "telegram"
    assert any("Telegram Bot" in line for line in outputs)

    app2, outputs2 = _build_app(
        tmp_path / "sub",
        inputs=["5", "11223344", "", "0"],
        secrets=["123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef"],
    )
    app2.vault.initialize("secret-pass-123", "secret-pass-123")
    app2._menu_conversation_ui()
    assert (
        app2.vault.get("telegram_bot")
        == "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef"
    )
    assert app2.config.get("telegram_allowed_user_id") == 11223344
    assert any("tersimpan" in line for line in outputs2)


def test_run_telegram_chat_filters_unauthorized_and_replies_authorized(
    tmp_path,
):
    app, outputs = _build_app(tmp_path)
    app.config.update(
        conversation_ui="telegram",
        telegram_allowed_user_id=777888,
    )

    class _FakeClient:
        def __init__(self):
            self.sent = []
            self.actions = []

        async def get_me(self):
            return {"username": "cyho_test_bot"}

        async def set_my_commands(self, commands):
            self.commands = commands
            return True

        async def get_updates(self, *, offset=None, timeout=25):
            del offset, timeout
            return [
                {
                    "update_id": 1,
                    "message": {
                        "from": {"id": 999999},
                        "chat": {"id": 999999},
                        "text": "Penyusup",
                    },
                },
                {
                    "update_id": 2,
                    "message": {
                        "from": {"id": 777888},
                        "chat": {"id": 777888},
                        "text": "/start",
                    },
                },
                {
                    "update_id": 3,
                    "message": {
                        "from": {"id": 777888},
                        "chat": {"id": 777888},
                        "text": "Halo bot",
                    },
                },
            ]

        async def send_chat_action(self, chat_id, action="typing"):
            self.actions.append((chat_id, action))

        async def send_message(self, chat_id, text):
            self.sent.append((chat_id, text))
            return [{"ok": True}]

    fake_client = _FakeClient()
    app._run_telegram_chat(client=fake_client, max_polls=1)

    assert all(chat_id == 777888 for chat_id, _ in fake_client.sent)
    assert len(fake_client.sent) == 2
    assert "CYHOEDDUSS-MNEMOS** terhubung" in fake_client.sent[0][1]
    assert "Echo: Halo bot" in fake_client.sent[1][1]
    assert fake_client.actions == [(777888, "typing")]
    assert any("@cyho_test_bot" in line for line in outputs)


def test_ui_command_allows_telegram_inside_conversation(tmp_path):
    app, outputs = _build_app(tmp_path)
    app._conversation_active = True
    app.handle_line("/ui telegram")
    assert app.config.get("conversation_ui") == "telegram"
    assert any("Telegram Bot" in line for line in outputs)

    app._conversation_active = False
    with pytest.raises(ValidationError):
        app.handle_line("/ui telegram")


def test_telegram_bot_client_sets_my_commands():
    captured = []

    def handler(request):
        if request.url.path.endswith("/setMyCommands"):
            captured.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(200, json={"ok": True, "result": True})
        return httpx.Response(404, json={"ok": False})

    client = TelegramBotClient(
        "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef",
        transport=httpx.MockTransport(handler),
    )
    ok = asyncio.run(client.set_my_commands(DEFAULT_TELEGRAM_COMMANDS))
    assert ok is True
    assert len(captured) == 1
    names = [item["command"] for item in captured[0]["commands"]]
    assert "start" in names
    assert "ingat_daftar" in names
    assert "history_list" in names
    assert "storage" in names


def test_translate_telegram_command_handles_aliases_bot_mention_and_vault_guard():
    assert translate_telegram_command("/provider_list@cyho_bot") == (
        "/provider list",
        None,
    )
    assert translate_telegram_command("/provider_select gemini") == (
        "/provider select gemini",
        None,
    )
    assert translate_telegram_command("/ds_search_on") == (
        "/ds-search on",
        None,
    )
    cmd, hint = translate_telegram_command("/provider_select")
    assert cmd is None
    assert "Contoh:" in hint

    cmd_vault, msg_vault = translate_telegram_command("/vault unlock")
    assert cmd_vault is None
    assert "Termux" in msg_vault


def test_default_telegram_commands_are_valid_and_include_modern_features():
    import re
    assert len(DEFAULT_TELEGRAM_COMMANDS) <= 100
    names = {cmd for cmd, _desc in DEFAULT_TELEGRAM_COMMANDS}
    for cmd, desc in DEFAULT_TELEGRAM_COMMANDS:
        assert re.fullmatch(r"[a-z0-9_]{1,32}", cmd)
        assert 3 <= len(desc) <= 256
    assert names == {
        "start", "new", "status", "logs", "history_list",
        "storage", "ingat_daftar", "search_engine", "help",
    }
    assert translate_telegram_command("/agent_on") == ("/agent on", None)
    assert translate_telegram_command("/schedule_delete 1") == ("/schedule delete 1", None)
    assert translate_telegram_command("/storage_access_on") == ("/storage access on", None)


def test_split_telegram_message_preserves_indentation():
    from cyhoedduss.telegram_bot.conversation_ui import split_telegram_message

    body = "```python\ndef f():\n" + "\n".join(f"    x = {i}" for i in range(25)) + "\n```"
    chunks = split_telegram_message(body, limit=120)
    assert len(chunks) >= 2
    assert any("\n    x =" in ch for ch in chunks[1:])


def test_split_telegram_message_preserves_code_fences():
    from cyhoedduss.telegram_bot.conversation_ui import split_telegram_message

    body = "```python\n" + "\n".join(f"print({i})" for i in range(40)) + "\n```"
    chunks = split_telegram_message(body, limit=120)
    assert len(chunks) >= 2
    for ch in chunks:
        assert ch.startswith("```python\n")
        assert ch.rstrip().endswith("```")
