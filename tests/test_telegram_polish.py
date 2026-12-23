import asyncio
import json

import httpx

from cyhoedduss.telegram_bot import (
    DEFAULT_TELEGRAM_COMMANDS,
    TelegramBotClient,
    build_back_menu_keyboard,
    build_history_keyboard,
    build_main_menu_keyboard,
    build_memory_pending_keyboard,
    build_selection_keyboard,
    markdown_to_telegram_html,
)


def test_markdown_to_telegram_html_formats_and_escapes():
    raw = (
        "### Judul\n"
        "Halo **Partner**, cek `a < b & c` dan *miring* serta ~~lama~~.\n"
        "- Satu\n"
        "[Repo](https://github.com/cyhoedduss/cyhoedduss-mnemos)\n"
        "[Bad](javascript:alert(1))\n"
        "```py\nif x < 1:\n    print('ok')\n```"
    )
    out = markdown_to_telegram_html(raw)
    assert "<b>Judul</b>" in out
    assert "<b>Partner</b>" in out
    assert "<code>a &lt; b &amp; c</code>" in out
    assert "<i>miring</i>" in out
    assert "<s>lama</s>" in out
    assert "• Satu" in out
    assert '<a href="https://github.com/cyhoedduss/cyhoedduss-mnemos">Repo</a>' in out
    assert '<a href="javascript:' not in out
    assert "<pre><code>if x &lt; 1:\n    print('ok')</code></pre>" in out


def test_default_telegram_commands_covers_core_features():
    names = {name for name, _ in DEFAULT_TELEGRAM_COMMANDS}
    assert names == {
        "start",
        "new",
        "status",
        "logs",
        "history_list",
        "storage",
        "ingat_daftar",
        "search_engine",
        "help",
    }

def test_inline_keyboard_builders():
    main_kb = build_main_menu_keyboard()
    assert len(main_kb["inline_keyboard"]) == 4
    assert build_back_menu_keyboard()["inline_keyboard"][0][0]["callback_data"] == "cmd:/start"

    mem_kb = build_memory_pending_keyboard([1, 2])
    assert mem_kb["inline_keyboard"][0][0]["callback_data"] == "cmd:/ingat_setujui 1"
    assert mem_kb["inline_keyboard"][0][1]["callback_data"] == "cmd:/ingat_tolak 1"

    hist_kb = build_history_keyboard([3])
    assert hist_kb["inline_keyboard"][0][0]["callback_data"] == "cmd:/history_continue 3"
    assert hist_kb["inline_keyboard"][0][2]["callback_data"] == "cmd:/history_delete 3"

    sel_kb = build_selection_keyboard(["gemini", "groq"], "/provider_select")
    assert sel_kb["inline_keyboard"][0][0]["callback_data"] == "cmd:/provider_select gemini"


def test_send_message_html_with_plain_fallback_and_callback_updates():
    calls = []

    def handler(request):
        body = json.loads(request.content.decode("utf-8"))
        calls.append((request.url.path, body))
        if request.url.path.endswith("/sendMessage") and body.get("parse_mode") == "HTML":
            return httpx.Response(
                200,
                json={"ok": False, "description": "Bad Request: can't parse entities"},
            )
        return httpx.Response(200, json={"ok": True, "result": True})

    transport = httpx.MockTransport(handler)
    client = TelegramBotClient(
        "123456:abcdefghijklmnopqrstuvwxyz12345",
        transport=transport,
    )

    asyncio.run(client.get_updates(offset=10, timeout=1))
    assert calls[0][1]["allowed_updates"] == ["message", "callback_query"]

    asyncio.run(
        client.send_message(99, "Halo **Partner**", reply_markup=build_back_menu_keyboard())
    )
    assert calls[1][1]["parse_mode"] == "HTML"
    assert calls[2][1].get("parse_mode") is None
    assert calls[2][1]["text"] == "Halo **Partner**"
    assert "reply_markup" in calls[2][1]


def test_peek_stream_and_edit_message_text_and_download_guard():
    from cyhoedduss.telegram_bot import TelegramBotError, TelegramConversationUI
    import pytest

    ui = TelegramConversationUI()
    ui.begin_stream()
    ui.write_stream("Halo ")
    assert ui.peek_stream() == "Halo"
    ui.write_stream("dunia")
    assert ui.peek_stream() == "Halo dunia"
    assert ui.drain_messages() == ["Halo dunia"]
    assert ui.peek_stream() == ""

    calls = []

    def handler(request):
        body = json.loads(request.content.decode("utf-8"))
        calls.append((request.url.path, body))
        if request.url.path.endswith("/editMessageText") and body.get("parse_mode") == "HTML":
            return httpx.Response(
                200,
                json={"ok": False, "description": "Bad Request: can't parse entities"},
            )
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 7}})

    client = TelegramBotClient(
        "123456:abcdefghijklmnopqrstuvwxyz12345",
        transport=httpx.MockTransport(handler),
    )
    asyncio.run(client.edit_message_text(1, 7, "**Hai**"))
    assert calls[0][1]["parse_mode"] == "HTML"
    assert calls[1][1].get("parse_mode") is None

    with pytest.raises(TelegramBotError):
        asyncio.run(client.download_file("../secret.txt"))


def test_telegram_sends_generated_image_with_generated_dir_fallback(tmp_path):
    from pathlib import Path
    from cyhoedduss.app import NexusApplication
    from cyhoedduss.storage.file_storage import FileStorageManager

    storage = FileStorageManager(root_dir=tmp_path / "storage")
    gen_dir = storage.ensure_ready() / "generated"
    gen_dir.mkdir(parents=True, exist_ok=True)
    img = gen_dir / "rumah_pegunungan.jpg"
    img.write_bytes(b"\xff\xd8\xffdemo")

    sent = []

    class DummyClient:
        async def send_chat_action(self, chat_id, action):
            sent.append(("action", chat_id, action))

        async def send_photo(self, chat_id, path, caption=None):
            sent.append(("photo", chat_id, Path(path).name, caption))

    app = object.__new__(NexusApplication)
    app.file_storage = storage
    app._generated_images_buffer = ["rumah_pegunungan.jpg"]
    app._send_telegram_text = lambda client, chat_id, text, reply_markup=None, edit_message_id=None: sent.append(
        ("text", chat_id, text)
    )

    app._flush_telegram_generated_images(DummyClient(), 123)
    assert any(item[0] == "photo" and item[2] == "rumah_pegunungan.jpg" for item in sent)
    assert app._generated_images_buffer == []
