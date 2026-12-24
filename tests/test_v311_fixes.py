import asyncio

from cyhoedduss.agent_loop import AgentLoopRunner
from cyhoedduss.app import NexusApplication
from cyhoedduss.models import ProviderRequest


def test_compaction_keeps_original_request():
    message = "PERMINTAAN_ASLI\n" + "x" * 27_000 + "\nHASIL_TERBARU"
    for provider in ("groq", "cloudflare"):
        out = AgentLoopRunner.compact_request_for_profile(
            ProviderRequest(message=message, model="m"), provider
        )
        assert len(out.message) < len(message)
        assert out.message.startswith("PERMINTAAN_ASLI")
        assert out.message.endswith("HASIL_TERBARU")


class FakeTelegram:
    """Meniru aturan offset Bot API: update belum di-ack dikirim ulang."""

    def __init__(self):
        self.queue = [_message(10, "perintah berjalan"), _message(11, "sebatch")]
        self.acked = 0

    async def get_updates(self, offset=None, **kwargs):
        if offset:
            self.acked = max(self.acked, offset)
        return [u for u in self.queue if u["update_id"] >= self.acked]

    async def send_message(self, chat_id, text, reply_markup=None, **kwargs):
        data = reply_markup["inline_keyboard"][0][0]["callback_data"]
        self.queue.append(_message(12, "pesan baru"))
        self.queue.append(
            {"update_id": 13, "callback_query": {"id": "q", "data": data, "from": {"id": 1}}}
        )
        return {"message_id": 1}

    async def answer_callback_query(self, *args, **kwargs):
        pass

    async def delete_message(self, *args, **kwargs):
        return True

    async def edit_message_text(self, *args, **kwargs):
        pass


def _message(update_id, text):
    return {"update_id": update_id, "message": {"text": text, "from": {"id": 1}}}


def test_confirm_does_not_requeue_current_batch():
    app = NexusApplication.__new__(NexusApplication)
    app._tg_next_offset = 12  # loop utama sudah menerima update 10 dan 11

    async def run():
        return app._telegram_confirm_tool(
            FakeTelegram(), 1, 1, "write_storage_file", "x", timeout=3
        )

    assert asyncio.run(run()) is True
    assert [u["update_id"] for u in app._pending_updates] == [12]
