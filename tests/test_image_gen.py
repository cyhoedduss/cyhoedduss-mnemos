import asyncio
import base64

import httpx

from cyhoedduss.image_gen import _slugify, generate_image_cloudflare
from cyhoedduss.telegram_bot import TelegramBotClient


def test_slugify_produces_safe_name():
    assert _slugify("Kucing Cyber-Punk! 2026") == "kucing_cyber_punk_2026"
    assert _slugify("!!!") == "gambar"


def test_generate_image_cloudflare_decodes_json_base64():
    fake_bytes = b"\xff\xd8\xfffake-jpg"
    b64 = base64.b64encode(fake_bytes).decode("ascii")

    def handler(request):
        assert "/accounts/acc123/ai/run/" in request.url.path
        return httpx.Response(200, json={"result": {"image": b64}})

    data, ext = asyncio.run(
        generate_image_cloudflare(
            "a sunset",
            "cf-token",
            "acc123",
            httpx_transport=httpx.MockTransport(handler),
        )
    )
    assert data == fake_bytes
    assert ext == ".jpg"


def test_telegram_client_send_photo(tmp_path):
    img = tmp_path / "demo.png"
    img.write_bytes(b"\x89PNGdemo")
    called = []

    def handler(request):
        called.append(request.url.path)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 42}})

    client = TelegramBotClient(
        "123456:abcdefghijklmnopqrstuvwxyz12345",
        transport=httpx.MockTransport(handler),
    )
    res = asyncio.run(client.send_photo(99, img, caption="Halo"))
    assert res["message_id"] == 42
    assert called[0].endswith("/sendPhoto")
