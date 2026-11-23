from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4

from .errors import ValidationError


def new_id() -> str:
    return str(uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class ProviderRequest:
    message: str
    model: str
    conversation_id: str | None = None
    system_instruction: str | None = None
    memory_context: tuple[str, ...] = ()

    def __post_init__(self):
        if not self.message.strip():
            raise ValidationError("Message cannot be empty.")
        if not self.model.strip():
            raise ValidationError("Model cannot be empty.")


@dataclass(frozen=True)
class ProviderResponse:
    provider: str
    model: str
    content: str
    request_id: str | None = None


@dataclass
class Persona:
    name: str
    instructions: str
    description: str = ""
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self):
        self.name = self.name.strip()
        self.instructions = self.instructions.strip()
        if not self.name or not self.instructions:
            raise ValidationError(
                "Persona name and instructions are required."
            )
        if len(self.name) > 80 or len(self.instructions) > 8000:
            raise ValidationError("Persona data exceeds allowed limits.")


@dataclass
class MemoryItem:
    content: str
    id: str = field(default_factory=new_id)
    category: str = "general"
    enabled: bool = True
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self):
        self.content = self.content.strip()
        self.category = self.category.strip()
        if not self.content:
            raise ValidationError("Memory content cannot be empty.")
        if len(self.content) > 2000:
            raise ValidationError("Memory content exceeds allowed limits.")
        if not self.category:
            raise ValidationError("Memory category cannot be empty.")
