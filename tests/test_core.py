import asyncio
import pytest

from cyhoedduss.core import CoreEngine
from cyhoedduss.errors import ProviderError, ProviderNotFoundError
from cyhoedduss.models import ProviderRequest, ProviderResponse, Persona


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




def test_unregister_provider_removes_provider_permissions():
    engine = CoreEngine()
    engine.register_provider(FakeProvider())
    engine.permission_manager.set_permission("test", "persona", True)

    engine.unregister_provider("test")

    assert engine.permission_manager.is_allowed("test", "persona") is False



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

def test_core_preserves_gemini_http_diagnostic():
    import asyncio
    import pytest
    from cyhoedduss.core import CoreEngine
    from cyhoedduss.errors import ProviderHTTPError
    from cyhoedduss.models import ProviderRequest

    class GeminiProvider:
        provider_id = "gemini"

        async def send(self, request):
            raise ProviderHTTPError(
                "Gemini HTTP 403 (PERMISSION_DENIED).", 403
            )

    engine = CoreEngine()
    engine.register_provider(GeminiProvider())

    with pytest.raises(ProviderHTTPError) as captured:
        asyncio.run(
            engine.send(
                "gemini",
                ProviderRequest("Test", "gemini-test"),
            )
        )

    assert captured.value.status_code == 403
    assert "PERMISSION_DENIED" in str(captured.value)


def test_core_keeps_other_provider_http_errors_generic():
    import asyncio
    import pytest
    from cyhoedduss.core import CoreEngine
    from cyhoedduss.errors import ProviderError, ProviderHTTPError
    from cyhoedduss.models import ProviderRequest

    class OtherProvider:
        provider_id = "groq"

        async def send(self, request):
            raise ProviderHTTPError("Sensitive diagnostic", 403)

    engine = CoreEngine()
    engine.register_provider(OtherProvider())

    with pytest.raises(ProviderError) as captured:
        asyncio.run(
            engine.send(
                "groq",
                ProviderRequest("Test", "groq-test"),
            )
        )

    assert str(captured.value) == "Request to provider 'groq' failed."
    assert "Sensitive diagnostic" not in str(captured.value)


def test_deepseek_web_authentication_uses_dedicated_vault_getter():
    from cyhoedduss.providers.deepseek_web import DeepSeekWebProviderAdapter

    token = "fake-deepseek-token-for-core-test"
    captured = {}

    class TestVault:
        def get_deepseek_web_token(self):
            return token

    adapter = DeepSeekWebProviderAdapter()

    async def fake_send_authenticated(request, credential):
        captured["credential"] = credential
        captured["request"] = request
        return ProviderResponse(
            "deepseek_web", request.model, "Authenticated"
        )

    adapter.send_authenticated = fake_send_authenticated
    engine = CoreEngine(vault_session_manager=TestVault())
    engine.register_provider(adapter)

    response = asyncio.run(
        engine.send(
            "deepseek_web",
            ProviderRequest(
                "Hello",
                "deepseek-web",
                system_instruction="Private system instruction",
                persona_instruction="Private Persona instruction",
            ),
        )
    )

    assert response.content == "Authenticated"
    assert captured["credential"] == token
    assert captured["request"].persona_instruction is None
    assert token not in repr(captured["request"])
    assert token not in repr(vars(engine))


def test_core_uses_persona_instruction_for_active_when_allowed():
    engine = CoreEngine()
    captured = {}
    calls = []

    class PersonaManagerStub:
        def instruction_for_active(self):
            calls.append("called")
            return "Active Persona instruction with user address: Partner"

    class InspectProvider:
        provider_id = "inspect_address"

        async def send(self, request):
            captured["persona_instruction"] = request.persona_instruction
            return ProviderResponse("inspect_address", request.model, "OK")

    engine.persona_manager = PersonaManagerStub()
    engine.register_provider(InspectProvider())
    engine.permission_manager.set_permission(
        "inspect_address", "persona", True
    )

    asyncio.run(
        engine.send("inspect_address", ProviderRequest("Hello", "model"))
    )

    assert calls == ["called"]
    assert captured["persona_instruction"] == (
        "Active Persona instruction with user address: Partner"
    )


def test_core_does_not_call_persona_instruction_when_not_allowed():
    engine = CoreEngine()
    captured = {}
    calls = []

    class PersonaManagerStub:
        def instruction_for_active(self):
            calls.append("called")
            return "Private Persona instruction"

    class InspectProvider:
        provider_id = "inspect_denied"

        async def send(self, request):
            captured["persona_instruction"] = request.persona_instruction
            return ProviderResponse("inspect_denied", request.model, "OK")

    engine.persona_manager = PersonaManagerStub()
    engine.register_provider(InspectProvider())

    asyncio.run(
        engine.send("inspect_denied", ProviderRequest("Hello", "model"))
    )

    assert calls == []
    assert captured["persona_instruction"] is None
