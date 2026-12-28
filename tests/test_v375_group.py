from cyhoedduss.agent_loop import ToolRegistry, ToolSpec
from cyhoedduss.app import NexusApplication
from cyhoedduss.models import ProviderResponse


def run(text, sender=7, **extra):
    sent, asked = [], []

    class Client:
        async def send_message(self, chat_id, body, **kwargs):
            sent.append(body)

        async def send_chat_action(self, chat_id, action):
            pass

    class Engine:
        async def send(self, provider, request):
            asked.append(request)
            return ProviderResponse(content="jawaban", provider=provider, model=request.model)

    app = NexusApplication.__new__(NexusApplication)
    app._tg_bot_username = "UjiBot"
    app.selected_provider = "gemini"
    app.selected_model = "model-uji"
    app.engine = Engine()
    full = ToolRegistry()
    for name in ("web_search", "read_url", "memory_search"):
        full.register(ToolSpec(name=name, description=name,
                               parameters={"type": "object", "properties": {}},
                               handler=lambda args: ""))
    app._build_agent_registry = lambda **kwargs: full
    message = {"from": {"id": sender}, "chat": {"id": -5, "type": "supergroup"}, "text": text, **extra}
    app._process_telegram_update(Client(), None, 7, {"message": message})
    return sent, asked


def test_owner_mention_gets_plain_answer():
    sent, asked = run("@ujibot apa kabar?")
    assert sent == ["jawaban"]
    assert asked[0].message == "apa kabar?"
    assert asked[0].memory_context is None
    assert asked[0].skip_persona is True
    assert {tool["name"] for tool in asked[0].tools} == {"web_search", "read_url"}


def test_group_ignores_everything_else():
    for args in (
        {"text": "apa kabar?"},
        {"text": "@UjiBotLain halo"},
        {"text": "/ingat daftar@UjiBot"},
        {"text": "@UjiBot halo", "sender": 8},
        {"text": "@UjiBot halo", "forward_date": 1},
    ):
        assert run(**args) == ([], []), args
