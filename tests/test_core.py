import asyncio
import pytest

from cyhoedduss.core import CoreEngine
from cyhoedduss.errors import ProviderError, ProviderNotFoundError
from cyhoedduss.models import ProviderRequest, ProviderResponse, Persona, MemoryItem


class FakeProvider:
    provider_id = "test"

    async def send(self, request):
        return ProviderResponse(
            provider="test",
            model=request.model,
            content="Test response",
        )


class BrokenProvider:
    provider_id = "broken"

    async def send(self, request):
        raise RuntimeError("Sensitive internal detail")


def test_provider_registration():
    engine = CoreEngine()
    engine.register_provider(FakeProvider())
    assert engine.list_providers() == ["test"]


def test_provider_not_found():
    engine = CoreEngine()
    with pytest.raises(ProviderNotFoundError):
        asyncio.run(engine.send("unknown", ProviderRequest("Hello", "model")))


def test_core_send():
    engine = CoreEngine()
    engine.register_provider(FakeProvider())

    response = asyncio.run(
        engine.send("test", ProviderRequest("Hello", "model"))
    )

    assert response.content == "Test response"
    assert response.provider == "test"


def test_persona_integration():
    engine = CoreEngine()
    engine.register_provider(FakeProvider())

    persona = engine.persona_manager.create(
        Persona(name="Researcher", instructions="Be precise.")
    )
    engine.persona_manager.select(persona.id)

    request = ProviderRequest("Hello", "model")
    captured = {}

    class InspectProvider:
        provider_id = "inspect"

        async def send(self, request):
            captured["system_instruction"] = request.system_instruction
            captured["persona_instruction"] = request.persona_instruction
            return ProviderResponse("inspect", request.model, "OK")

    engine.register_provider(InspectProvider())
    engine.permission_manager.set_permission("inspect", "persona", True)
    request = ProviderRequest(
        "Hello", "model", system_instruction="Caller instruction."
    )
    asyncio.run(engine.send("inspect", request))

    assert captured["system_instruction"] == "Caller instruction."
    assert captured["persona_instruction"] == "Be precise."


def test_memory_disabled_by_default():
    engine = CoreEngine()
    engine.memory_manager.add(MemoryItem("Python project"))
    assert engine.memory_manager.enabled is False
    assert engine.memory_manager.retrieve("Python") == []


def test_memory_enabled():
    engine = CoreEngine()
    engine.memory_manager.add(MemoryItem("Python project"))
    engine.memory_manager.set_enabled(True)
    assert len(engine.memory_manager.retrieve("Python")) == 1


def test_provider_errors_are_sanitized():
    engine = CoreEngine()
    engine.register_provider(BrokenProvider())

    with pytest.raises(ProviderError) as error:
        asyncio.run(
            engine.send("broken", ProviderRequest("Hello", "model"))
        )

    assert "Sensitive internal detail" not in str(error.value)


def test_core_uses_provider_registry():
    engine = CoreEngine()
    engine.register_provider(FakeProvider())

    assert engine.provider_registry.get("test") is not None
    assert engine.list_providers() == ["test"]


def test_core_unregister_provider():
    engine = CoreEngine()
    engine.register_provider(FakeProvider())

    engine.unregister_provider("test")

    assert engine.list_providers() == []

    with pytest.raises(ProviderNotFoundError):
        engine.provider_registry.get("test")


def test_registry_normalizes_provider_id():
    engine = CoreEngine()
    engine.register_provider(FakeProvider())

    assert engine.provider_registry.get(" TEST ") is not None


def test_core_default_provider():
    engine = CoreEngine()
    engine.register_provider(FakeProvider())
    engine.set_default_provider("test")

    response = asyncio.run(
        engine.send_default(ProviderRequest("Hello", "model"))
    )

    assert response.provider == "test"


def test_explicit_provider_overrides_default():
    engine = CoreEngine()
    engine.register_provider(FakeProvider())
    engine.register_provider(
        type(
            "SecondProvider",
            (),
            {
                "provider_id": "second",
                "send": lambda self, request: asyncio.sleep(
                    0,
                    result=ProviderResponse(
                        "second", request.model, "Second response"
                    ),
                ),
            },
        )()
    )

    engine.set_default_provider("test")

    response = asyncio.run(
        engine.send("second", ProviderRequest("Hello", "model"))
    )

    assert response.provider == "second"


def test_unregister_default_provider_clears_default():
    engine = CoreEngine()
    engine.register_provider(FakeProvider())
    engine.set_default_provider("test")

    engine.unregister_provider("test")

    assert engine.provider_router.default_provider is None


def test_core_without_default_provider_rejects_default_send():
    engine = CoreEngine()

    with pytest.raises(ProviderNotFoundError):
        asyncio.run(
            engine.send_default(ProviderRequest("Hello", "model"))
        )


def test_persona_is_not_sent_without_provider_permission():
    engine = CoreEngine()
    captured = {}

    persona = engine.persona_manager.create(
        Persona(name="Private", instructions="Private instruction.")
    )
    engine.persona_manager.select(persona.id)

    class InspectProvider:
        provider_id = "inspect"

        async def send(self, request):
            captured["system_instruction"] = request.system_instruction
            captured["persona_instruction"] = request.persona_instruction
            return ProviderResponse("inspect", request.model, "OK")

    engine.register_provider(InspectProvider())
    asyncio.run(engine.send("inspect", ProviderRequest("Hello", "model")))

    assert captured["system_instruction"] is None
    assert captured["persona_instruction"] is None


def test_memory_requires_global_and_provider_permission():
    engine = CoreEngine()
    engine.memory_manager.add(MemoryItem("Private Python context"))
    engine.memory_manager.set_enabled(True)
    captured = {}

    class InspectProvider:
        provider_id = "inspect"

        async def send(self, request):
            captured["memory_context"] = request.memory_context
            return ProviderResponse("inspect", request.model, "OK")

    engine.register_provider(InspectProvider())

    asyncio.run(engine.send("inspect", ProviderRequest("Python", "model")))
    assert captured["memory_context"] == ()

    engine.permission_manager.set_permission("inspect", "memory", True)
    asyncio.run(engine.send("inspect", ProviderRequest("Python", "model")))
    assert captured["memory_context"] == ("Private Python context",)


def test_unregister_provider_removes_provider_permissions():
    engine = CoreEngine()
    engine.register_provider(FakeProvider())
    engine.permission_manager.set_permission("test", "persona", True)
    engine.permission_manager.set_permission("test", "memory", True)

    engine.unregister_provider("test")

    assert engine.permission_manager.is_allowed("test", "persona") is False
    assert engine.permission_manager.is_allowed("test", "memory") is False


def test_request_memory_context_cannot_bypass_provider_permission():
    engine = CoreEngine()
    captured = {}

    class InspectProvider:
        provider_id = "inspect"

        async def send(self, request):
            captured["memory_context"] = request.memory_context
            return ProviderResponse("inspect", request.model, "OK")

    engine.register_provider(InspectProvider())

    request = ProviderRequest(
        "Hello",
        "model",
        memory_context=("Injected private context",),
    )
    asyncio.run(engine.send("inspect", request))

    assert captured["memory_context"] == ()

def test_core_authentication_rejects_locked_vault(tmp_path):
    from cyhoedduss.vault_session import VaultSessionManager

    class AuthProvider:
        provider_id = "secure"
        requires_credentials = True

        async def send(self, request):
            raise AssertionError("Unauthenticated path must not be used.")

        async def send_authenticated(self, request, credential):
            raise AssertionError("Locked Vault must prevent forwarding.")

    vault = VaultSessionManager(tmp_path / "vault.json")
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(AuthProvider())

    with pytest.raises(ProviderError):
        asyncio.run(
            engine.send("secure", ProviderRequest("Hello", "model"))
        )


def test_core_authentication_rejects_missing_credential():
    class EmptyVault:
        def get(self, provider_id):
            return None

    class AuthProvider:
        provider_id = "secure"
        requires_credentials = True

        async def send(self, request):
            raise AssertionError("Unauthenticated path must not be used.")

        async def send_authenticated(self, request, credential):
            raise AssertionError("Missing credential must not be forwarded.")

    engine = CoreEngine(vault_session_manager=EmptyVault())
    engine.register_provider(AuthProvider())

    with pytest.raises(ProviderError):
        asyncio.run(
            engine.send("secure", ProviderRequest("Hello", "model"))
        )


def test_core_authentication_forwards_credential_transiently():
    secret = "test-secret-never-log"
    captured = {}

    class TestVault:
        def get(self, provider_id):
            assert provider_id == "secure"
            return secret

    class AuthProvider:
        provider_id = "secure"
        requires_credentials = True

        async def send(self, request):
            raise AssertionError("Unauthenticated path must not be used.")

        async def send_authenticated(self, request, credential):
            captured["credential"] = credential
            captured["request"] = request
            return ProviderResponse("secure", request.model, "Authenticated")

    vault = TestVault()
    adapter = AuthProvider()
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(adapter)

    response = asyncio.run(
        engine.send("secure", ProviderRequest("Hello", "model"))
    )

    assert response.content == "Authenticated"
    assert captured["credential"] == secret
    assert secret not in repr(captured["request"])
    assert secret not in repr(vars(engine))
    assert secret not in repr(vars(adapter))


def test_legacy_provider_works_without_vault():
    engine = CoreEngine()
    engine.register_provider(FakeProvider())

    response = asyncio.run(
        engine.send("test", ProviderRequest("Hello", "model"))
    )

    assert response.content == "Test response"



@pytest.mark.parametrize(
    "response_model,content,request_id,usage",
    [
        ("other-model", "Valid answer", None, None),
        ("model", "", None, None),
        ("model", "   ", None, None),
        ("model", None, None, None),
        ("model", "Valid answer", [], None),
        ("model", "Valid answer", None, {}),
        ("model", "Valid answer", "\x00", None),
        ("model", "Invalid\x00answer", None, None),
    ],
)
def test_core_rejects_malformed_provider_response(
    response_model, content, request_id, usage
):
    class MalformedProvider:
        provider_id = "malformed"

        async def send(self, request):
            return ProviderResponse(
                "malformed",
                response_model,
                content,
                request_id=request_id,
                usage=usage,
            )

    engine = CoreEngine()
    engine.register_provider(MalformedProvider())

    with pytest.raises(ProviderError):
        asyncio.run(
            engine.send("malformed", ProviderRequest("Hello", "model"))
        )


@pytest.mark.parametrize("identity", [None, 123, [], {}])
def test_core_rejects_non_string_response_identity(identity):
    class MalformedProvider:
        provider_id = "malformed"

        async def send(self, request):
            return ProviderResponse(identity, request.model, "Invalid")

    engine = CoreEngine()
    engine.register_provider(MalformedProvider())

    with pytest.raises(ProviderError, match="invalid response identity"):
        asyncio.run(
            engine.send("malformed", ProviderRequest("Hello", "model"))
        )
