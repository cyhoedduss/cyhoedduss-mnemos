import pytest

from cyhoedduss.errors import ValidationError
from cyhoedduss.models import ProviderRequest


def test_valid_request_is_accepted():
    request = ProviderRequest("Hello", "model")
    assert request.message == "Hello"


@pytest.mark.parametrize(
    "message,model",
    [
        (None, "model"),
        (123, "model"),
        ("", "model"),
        ("   ", "model"),
        ("Hello", None),
        ("Hello", 123),
        ("Hello", ""),
        ("Hello", "   "),
    ],
)
def test_invalid_message_or_model_rejected(message, model):
    with pytest.raises(ValidationError):
        ProviderRequest(message, model)


def test_message_length_limit():
    ProviderRequest("A" * 32_000, "model")

    with pytest.raises(ValidationError):
        ProviderRequest("A" * 32_001, "model")


def test_model_length_limit():
    ProviderRequest("Hello", "m" * 128)

    with pytest.raises(ValidationError):
        ProviderRequest("Hello", "m" * 129)


def test_system_instruction_length_limit():
    ProviderRequest("Hello", "model", system_instruction="A" * 16_000)

    with pytest.raises(ValidationError):
        ProviderRequest("Hello", "model", system_instruction="A" * 16_001)


def test_persona_instruction_validation():
    ProviderRequest(
        "Hello", "model", persona_instruction="Be precise."
    )
    ProviderRequest(
        "Hello", "model", persona_instruction="A" * 8000
    )
    with pytest.raises(ValidationError):
        ProviderRequest(
            "Hello", "model", persona_instruction="A" * 8001
        )
    with pytest.raises(ValidationError):
        ProviderRequest(
            "Hello", "model", persona_instruction=123
        )


def test_conversation_id_validation():
    ProviderRequest("Hello", "model", conversation_id="session-1")

    with pytest.raises(ValidationError):
        ProviderRequest("Hello", "model", conversation_id=123)

    with pytest.raises(ValidationError):
        ProviderRequest("Hello", "model", conversation_id=" ")


def test_memory_context_must_be_tuple():
    with pytest.raises(ValidationError):
        ProviderRequest("Hello", "model", memory_context=["memory"])


def test_memory_item_count_limit():
    ProviderRequest("Hello", "model", memory_context=("x",) * 100)

    with pytest.raises(ValidationError):
        ProviderRequest("Hello", "model", memory_context=("x",) * 101)


def test_memory_item_length_limit():
    ProviderRequest("Hello", "model", memory_context=("x" * 2_000,))

    with pytest.raises(ValidationError):
        ProviderRequest("Hello", "model", memory_context=("x" * 2_001,))


def test_memory_total_length_limit():
    context = ("x" * 2_000,) * 50
    ProviderRequest("Hello", "model", memory_context=context)

    oversized = ("x" * 2_000,) * 50 + ("x",)

    with pytest.raises(ValidationError):
        ProviderRequest("Hello", "model", memory_context=oversized)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"message": "Hello\x00"},
        {"model": "model\x00"},
        {"system_instruction": "instruction\x00"},
        {"persona_instruction": "persona\x00"},
        {"conversation_id": "session\x00"},
        {"memory_context": ("memory\x00",)},
    ],
)
def test_null_character_rejected(kwargs):
    values = {
        "message": "Hello",
        "model": "model",
    }
    values.update(kwargs)

    with pytest.raises(ValidationError):
        ProviderRequest(**values)


def test_invalid_utf8_surrogate_rejected():
    with pytest.raises(ValidationError):
        ProviderRequest("Hello\ud800", "model")


def test_request_is_revalidated_before_provider_routing():
    from cyhoedduss.core import CoreEngine

    class MustNotBeCalledRouter:
        registry = None

        def resolve(self, provider_id):
            raise AssertionError("Provider routing happened before validation.")

    engine = CoreEngine()
    engine.provider_router = MustNotBeCalledRouter()

    request = ProviderRequest("Hello", "model")
    object.__setattr__(request, "message", " ")

    import asyncio

    with pytest.raises(ValidationError):
        asyncio.run(engine.send("test", request))
