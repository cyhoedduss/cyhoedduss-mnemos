import pytest

from cyhoedduss.errors import PersonaError
from cyhoedduss.models import Persona
from cyhoedduss.persona.manager import PersonaManager


def test_persona_crud():
    manager = PersonaManager()
    persona = manager.create(
        Persona(name="Researcher", instructions="Be accurate.")
    )

    assert manager.get(persona.id).name == "Researcher"
    assert len(manager.list_all()) == 1

    manager.update(persona.id, name="Analyst")
    assert manager.get(persona.id).name == "Analyst"

    manager.select(persona.id)
    assert manager.active().id == persona.id

    manager.delete(persona.id)
    assert manager.active() is None
    assert manager.list_all() == []


def test_invalid_update_does_not_change_persona():
    manager = PersonaManager()
    persona = manager.create(
        Persona(name="Researcher", instructions="Be accurate.")
    )

    with pytest.raises(PersonaError):
        manager.update(persona.id, name="")

    assert persona.name == "Researcher"
    assert persona.instructions == "Be accurate."


def test_persona_not_found():
    manager = PersonaManager()

    with pytest.raises(PersonaError):
        manager.get("missing")
