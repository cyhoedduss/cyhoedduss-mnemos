from copy import deepcopy

from ..errors import PersonaError
from ..models import Persona, utc_now


class PersonaManager:
    """In-memory Persona manager with defensive copies."""

    def __init__(self):
        self._personas: dict[str, Persona] = {}
        self._active_id: str | None = None

    def create(self, persona: Persona) -> Persona:
        if not isinstance(persona, Persona):
            raise PersonaError("Invalid Persona object.")
        if persona.id in self._personas:
            raise PersonaError("Persona ID already exists.")
        self._personas[persona.id] = deepcopy(persona)
        return deepcopy(self._personas[persona.id])

    def get(self, persona_id: str) -> Persona:
        try:
            return deepcopy(self._personas[persona_id])
        except KeyError:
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
    ) -> Persona:
        try:
            persona = self._personas[persona_id]
        except KeyError:
            raise PersonaError("Persona not found.") from None

        new_name = persona.name if name is None else name.strip()
        new_instructions = (
            persona.instructions if instructions is None
            else instructions.strip()
        )
        new_description = (
            persona.description if description is None
            else description
        )

        if not new_name or not new_instructions:
            raise PersonaError("Name and instructions are required.")

        if len(new_name) > 80 or len(new_instructions) > 8000:
            raise PersonaError("Persona data exceeds allowed limits.")

        persona.name = new_name
        persona.instructions = new_instructions
        persona.description = new_description
        persona.updated_at = utc_now()
        return deepcopy(persona)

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
