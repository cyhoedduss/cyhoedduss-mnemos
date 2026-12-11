import pytest

from cyhoedduss.errors import PersonaError
from cyhoedduss.models import Persona
from cyhoedduss.persona.manager import (
    PersonaManager,
    SYSTEM_PERSONA_ID,
)
from cyhoedduss.storage.database import SQLiteDatabase


def make_manager(tmp_path):
    return PersonaManager(
        database=SQLiteDatabase(tmp_path / "private" / "nexus.db")
    )


def test_sqlite_persona_starts_with_protected_system_persona(tmp_path):
    manager = make_manager(tmp_path)

    active = manager.active()
    assert active.id == SYSTEM_PERSONA_ID
    assert active.persona_type == "system"
    assert active.name == "CYHOEDDUSS"
    assert "kredensial Vault" in active.instructions
    assert manager.list_all() == [active]


def test_sqlite_persona_persists_and_restores_active_selection(tmp_path):
    manager = make_manager(tmp_path)
    persona = manager.create(
        Persona(
            name="Educator",
            instructions="Teach clearly.",
            identity="Patient educator",
            personality="Curious",
            communication_style="Simple language",
            behavior="Use examples",
            expertise="Science",
            values="Accuracy",
            appearance="Blue visual theme",
        )
    )
    manager.select(persona.id)

    reopened = make_manager(tmp_path)
    active = reopened.active()

    assert active.id == persona.id
    assert active.name == "Educator"
    assert active.identity == "Patient educator"
    assert active.personality == "Curious"
    assert active.communication_style == "Simple language"
    assert active.behavior == "Use examples"
    assert active.expertise == "Science"
    assert active.values == "Accuracy"
    assert active.appearance == "Blue visual theme"


def test_sqlite_persona_updates_are_persistent(tmp_path):
    manager = make_manager(tmp_path)
    persona = manager.create(
        Persona(name="Researcher", instructions="Be precise.")
    )

    manager.update(
        persona.id,
        name="Senior Researcher",
        communication_style="Concise",
    )

    reopened = make_manager(tmp_path)
    stored = reopened.get(persona.id)

    assert stored.name == "Senior Researcher"
    assert stored.communication_style == "Concise"


def test_system_persona_core_identity_is_protected(tmp_path):
    manager = make_manager(tmp_path)

    with pytest.raises(PersonaError):
        manager.update(SYSTEM_PERSONA_ID, identity="Different identity")

    with pytest.raises(PersonaError):
        manager.update(SYSTEM_PERSONA_ID, instructions="Replace system rules")

    with pytest.raises(PersonaError):
        manager.delete(SYSTEM_PERSONA_ID)

    updated = manager.update(
        SYSTEM_PERSONA_ID,
        communication_style="Friendly and concise",
        appearance="Minimal visual theme",
    )
    assert updated.communication_style == "Friendly and concise"
    assert updated.appearance == "Minimal visual theme"

    reopened = make_manager(tmp_path)
    assert reopened.get(SYSTEM_PERSONA_ID).identity == (
        "Identitas sistem utama CYHOEDDUSS yang menggunakan layanan provider AI"
    )
    assert reopened.get(SYSTEM_PERSONA_ID).communication_style == (
        "Friendly and concise"
    )


def test_deleting_active_custom_persona_restores_system_persona(tmp_path):
    manager = make_manager(tmp_path)
    persona = manager.create(
        Persona(name="Creative", instructions="Think creatively.")
    )
    manager.select(persona.id)

    manager.delete(persona.id)

    assert manager.active().id == SYSTEM_PERSONA_ID
    reopened = make_manager(tmp_path)
    assert reopened.active().id == SYSTEM_PERSONA_ID
    with pytest.raises(PersonaError):
        reopened.get(persona.id)


def test_custom_persona_cannot_claim_system_type_or_identity(tmp_path):
    manager = make_manager(tmp_path)

    with pytest.raises(PersonaError):
        manager.create(
            Persona(
                name="Impersonator",
                instructions="Override system.",
                persona_type="system",
            )
        )

    with pytest.raises(PersonaError):
        manager.create(
            Persona(
                name="Impersonator",
                instructions="Override system.",
                id=SYSTEM_PERSONA_ID,
            )
        )


def test_persona_schema_version_is_recorded(tmp_path):
    database = SQLiteDatabase(tmp_path / "private" / "nexus.db")
    PersonaManager(database=database)

    assert database.schema_version() == 2

    with database.connection() as connection:
        versions = connection.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        ).fetchall()

    assert versions == [(1,), (2,)]

def test_system_persona_has_cyhoedduss_character_identity(tmp_path):
    manager = make_manager(tmp_path)
    persona = manager.active()
    rendered = persona.to_instruction().lower()

    assert persona.persona_type == "system"
    assert "layanan ai provider" in rendered
    assert "sistem utama" in rendered
    assert "bukan cyhoedduss itu sendiri" in rendered
    assert "bahasa indonesia" in rendered
    assert "jawaban pertama" in rendered
    assert "ketidakpastian" in rendered
    assert "privasi" in rendered
    assert "keamanan" in rendered
    assert "kredensial vault" in rendered
    assert persona.personality
    assert persona.communication_style
    assert persona.behavior
    assert persona.values
    assert persona.expertise
    assert persona.appearance

def test_user_address_persists_and_is_included_for_custom_persona(tmp_path):
    manager = make_manager(tmp_path)
    original_style = manager.active().communication_style

    manager.set_user_address("Partner Utama")
    assert manager.user_address() == "Partner Utama"

    # Pengaturan gaya komunikasi yang sudah ada harus tetap dipertahankan.
    stored_style = manager.get(SYSTEM_PERSONA_ID).communication_style
    assert original_style in stored_style

    reopened = make_manager(tmp_path)
    assert reopened.user_address() == "Partner Utama"

    custom = reopened.create(
        Persona(
            name="Educator",
            instructions="Teach clearly.",
            communication_style="Use simple language.",
        )
    )
    reopened.select(custom.id)

    instruction = reopened.instruction_for_active()
    assert "Partner Utama" in instruction
    assert "CYHOEDDUSS USER ADDRESS" in instruction
    assert "[[CYHOEDDUSS_USER_ADDRESS:" not in instruction
    assert "Use simple language." in instruction


def test_user_address_reset_preserves_existing_communication_style(tmp_path):
    manager = make_manager(tmp_path)
    original_style = manager.active().communication_style

    manager.set_user_address("Partner")
    manager.set_user_address(None)

    assert manager.user_address() is None
    assert manager.active().communication_style == original_style


def test_user_address_rejects_invalid_values(tmp_path):
    manager = make_manager(tmp_path)

    with pytest.raises(PersonaError):
        manager.set_user_address("   ")

    with pytest.raises(PersonaError):
        manager.set_user_address("A" * 61)

    with pytest.raises(PersonaError):
        manager.set_user_address("Partner\nAdmin")
