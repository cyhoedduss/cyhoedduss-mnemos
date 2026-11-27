from datetime import datetime, timezone
import pytest

from cyhoedduss.errors import PersonaError, ValidationError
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

def test_persona_update_rejects_invalid_description_without_mutation():
    manager = PersonaManager()
    persona = manager.create(
        Persona(name="Researcher", instructions="Be accurate.")
    )

    with pytest.raises(PersonaError):
        manager.update(persona.id, description="x" * 1001)

    stored = manager.get(persona.id)
    assert stored.description == ""
    assert stored.name == "Researcher"


@pytest.mark.parametrize("field,value", [
    ("name", None),
    ("name", "Bad\x00Name"),
    ("name", "\ud800"),
    ("instructions", 123),
    ("instructions", "Bad\x00Instruction"),
    ("instructions", "\ud800"),
    ("description", 123),
    ("description", "Bad\x00Description"),
    ("description", "x" * 1001),
    ("id", "x" * 65),
])

def test_persona_rejects_invalid_fields(field, value):
    values = {
        "name": "Valid Persona",
        "instructions": "Valid instructions",
    }
    values[field] = value

    with pytest.raises(ValidationError):
        Persona(**values)


def test_persona_manager_revalidates_mutated_input():
    manager = PersonaManager()
    persona = Persona(name="Valid Persona", instructions="Valid instructions")
    persona.instructions = "Bad\x00Instruction"

    with pytest.raises(PersonaError):
        manager.create(persona)


@pytest.mark.parametrize(
    "field,value",
    [
        ("created_at", None),
        ("created_at", "2026-11-25T00:00:00Z"),
        ("created_at", datetime(2026, 1, 1)),
        ("updated_at", 123),
        ("updated_at", datetime(2026, 1, 1)),
        ("updated_at", None),
    ],
)
def test_persona_rejects_invalid_timestamps(field, value):
    values = {
        "name": "Researcher",
        "instructions": "Be accurate.",
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }
    values[field] = value
    with pytest.raises(ValidationError):
        Persona(**values)


def test_persona_accepts_timezone_aware_timestamps():
    timestamp = datetime.now(timezone.utc)
    persona = Persona(
        name="Researcher",
        instructions="Be accurate.",
        created_at=timestamp,
        updated_at=timestamp,
    )
    assert persona.created_at is timestamp
    assert persona.updated_at is timestamp


def test_persona_character_fields_and_instruction_rendering():
    persona = Persona(
        name="Educator",
        instructions="Be helpful.",
        identity="A patient educator",
        personality="Curious and calm",
        communication_style="Use clear language",
        behavior="Explain concepts step by step",
        expertise="Science",
    )
    rendered = persona.to_instruction()
    assert "Identity:" in rendered
    assert "Personality:" in rendered
    assert "Communication style:" in rendered
    assert "Behavior:" in rendered
    assert "Expertise:" in rendered
    assert "Instructions:" in rendered
    assert "Be helpful." in rendered


def test_persona_legacy_instruction_remains_unchanged():
    persona = Persona(name="Researcher", instructions="Be accurate.")
    assert persona.to_instruction() == "Be accurate."


def test_persona_manager_updates_character_fields():
    manager = PersonaManager()
    persona = manager.create(
        Persona(name="Educator", instructions="Be helpful.")
    )
    updated = manager.update(
        persona.id,
        identity="Patient teacher",
        personality="Calm",
        communication_style="Simple language",
        behavior="Explain clearly",
        expertise="Mathematics",
    )
    assert updated.identity == "Patient teacher"
    assert updated.personality == "Calm"
    assert updated.communication_style == "Simple language"
    assert updated.behavior == "Explain clearly"
    assert updated.expertise == "Mathematics"


@pytest.mark.parametrize(
    "field,value",
    [
        ("identity", "x" * 1001),
        ("personality", "x" * 1001),
        ("communication_style", "x" * 1001),
        ("behavior", "x" * 1001),
        ("expertise", "x" * 1001),
        ("identity", "Bad\x00Value"),
    ],
)
def test_persona_rejects_invalid_character_fields(field, value):
    values = {"name": "Valid", "instructions": "Be helpful."}
    values[field] = value
    with pytest.raises(ValidationError):
        Persona(**values)


def test_persona_manager_rejects_invalid_character_update_without_mutation():
    manager = PersonaManager()
    persona = manager.create(
        Persona(name="Educator", instructions="Be helpful.")
    )
    with pytest.raises(PersonaError):
        manager.update(persona.id, personality="x" * 1001)
    assert manager.get(persona.id).personality == ""
