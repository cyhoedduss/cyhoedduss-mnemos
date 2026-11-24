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


def test_persona_manager_uses_defensive_copies():
    manager = PersonaManager()
    original = Persona(name="Researcher", instructions="Be accurate.")

    created = manager.create(original)
    original.instructions = "Changed on input object"
    created.name = "Changed on returned object"

    stored = manager.get(created.id)
    assert stored.name == "Researcher"
    assert stored.instructions == "Be accurate."

    stored.instructions = "Changed on get result"
    listed = manager.list_all()
    listed[0].instructions = "Changed on list result"

    manager.select(created.id)
    active = manager.active()
    active.instructions = "Changed on active result"

    assert manager.get(created.id).instructions == "Be accurate."


def test_persona_update_changes_internal_object_and_returns_copy():
    manager = PersonaManager()
    persona = manager.create(
        Persona(name="Researcher", instructions="Be accurate.")
    )

    updated = manager.update(persona.id, instructions="Be precise.")
    updated.instructions = "Changed externally"

    assert manager.get(persona.id).instructions == "Be precise."
