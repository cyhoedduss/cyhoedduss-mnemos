from copy import deepcopy

from ..errors import PersonaError, ValidationError
from ..models import Persona, utc_now


class PersonaManager:
    """In-memory Persona manager with defensive copies."""

    def __init__(self):
        self._personas: dict[str, Persona] = {}
        self._active_id: str | None = None

    def create(self, persona: Persona) -> Persona:
        if not isinstance(persona, Persona):
            raise PersonaError("Invalid Persona object.")
        try:
            stored = deepcopy(persona)
            stored.validate()
        except (ValidationError, TypeError, AttributeError):
            raise PersonaError("Invalid Persona data.") from None
        if stored.id in self._personas:
            raise PersonaError("Persona ID already exists.")
        self._personas[stored.id] = stored
        return deepcopy(stored)

    def get(self, persona_id: str) -> Persona:
        try:
            return deepcopy(self._personas[persona_id])
        except (KeyError, TypeError):
            raise PersonaError("Persona not found.") from None

    def list_all(self) -> list[Persona]:
        return deepcopy(list(self._personas.values()))

    def update(
        self,
        persona_id: str,
        *,
        name: str | None = None,
        instructions: str | None = None,
        description: str | None = None,
        identity: str | None = None,
        personality: str | None = None,
        communication_style: str | None = None,
        behavior: str | None = None,
        expertise: str | None = None,
        values: str | None = None,
    ) -> Persona:
        try:
            persona = self._personas[persona_id]
        except (KeyError, TypeError):
            raise PersonaError("Persona not found.") from None

        fields = (
            "name", "instructions", "description", "identity",
            "personality", "communication_style", "behavior", "expertise", "values",
        )
        changes = {
            "name": name,
            "instructions": instructions,
            "description": description,
            "identity": identity,
            "personality": personality,
            "communication_style": communication_style,
            "behavior": behavior,
            "expertise": expertise,
            "values": values,
        }
        values = {
            field: getattr(persona, field) if changes[field] is None
            else changes[field]
            for field in fields
        }

        try:
            candidate = Persona(
                **values,
                id=persona.id,
                created_at=persona.created_at,
                updated_at=utc_now(),
            )
            candidate.validate()
        except (ValidationError, TypeError, AttributeError):
            raise PersonaError("Invalid Persona data.") from None

        self._personas[persona_id] = candidate
        return deepcopy(candidate)

    def select(self, persona_id: str) -> Persona:
        persona = self.get(persona_id)
        self._active_id = persona.id
        return persona

    def active(self) -> Persona | None:
        if self._active_id is None:
            return None
        return self.get(self._active_id)

    def delete(self, persona_id: str) -> None:
        self.get(persona_id)
        del self._personas[persona_id]
        if self._active_id == persona_id:
            self._active_id = None
