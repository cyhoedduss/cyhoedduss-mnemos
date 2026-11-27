from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import ClassVar
from uuid import uuid4

from .errors import ValidationError


def new_id() -> str:
    return str(uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class ProviderRequest:
    MAX_MESSAGE_LENGTH: ClassVar[int] = 32_000
    MAX_MODEL_LENGTH: ClassVar[int] = 128
    MAX_SYSTEM_INSTRUCTION_LENGTH: ClassVar[int] = 16_000
    MAX_CONVERSATION_ID_LENGTH: ClassVar[int] = 128
    MAX_MEMORY_ITEMS: ClassVar[int] = 100
    MAX_MEMORY_ITEM_LENGTH: ClassVar[int] = 2_000
    MAX_MEMORY_TOTAL_LENGTH: ClassVar[int] = 100_000

    message: str
    model: str
    conversation_id: str | None = None
    system_instruction: str | None = None
    memory_context: tuple[str, ...] = ()
    persona_instruction: str | None = None

    def __post_init__(self):
        self.validate()

    @staticmethod
    def _validate_text(value, field_name, max_length, allow_empty=False):
        if not isinstance(value, str):
            raise ValidationError(f"{field_name} must be text.")

        if not allow_empty and not value.strip():
            raise ValidationError(f"{field_name} cannot be empty.")

        if len(value) > max_length:
            raise ValidationError(f"{field_name} exceeds allowed limits.")

        if "\x00" in value:
            raise ValidationError(f"{field_name} contains invalid characters.")

        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise ValidationError(
                f"{field_name} contains invalid text encoding."
            ) from None

    def validate(self):
        self._validate_text(
            self.message,
            "Message",
            self.MAX_MESSAGE_LENGTH,
        )
        self._validate_text(
            self.model,
            "Model",
            self.MAX_MODEL_LENGTH,
        )

        if self.conversation_id is not None:
            self._validate_text(
                self.conversation_id,
                "Conversation ID",
                self.MAX_CONVERSATION_ID_LENGTH,
            )

        if self.system_instruction is not None:
            self._validate_text(
                self.system_instruction,
                "System instruction",
                self.MAX_SYSTEM_INSTRUCTION_LENGTH,
                allow_empty=True,
            )

        if self.persona_instruction is not None:
            self._validate_text(
                self.persona_instruction,
                "Persona instruction",
                8000,
                allow_empty=True,
            )

        if not isinstance(self.memory_context, tuple):
            raise ValidationError("Memory context must be a tuple.")

        if len(self.memory_context) > self.MAX_MEMORY_ITEMS:
            raise ValidationError("Too many memory context items.")

        total_length = 0

        for item in self.memory_context:
            self._validate_text(
                item,
                "Memory context item",
                self.MAX_MEMORY_ITEM_LENGTH,
            )
            total_length += len(item)

        if total_length > self.MAX_MEMORY_TOTAL_LENGTH:
            raise ValidationError("Memory context exceeds allowed limits.")


@dataclass(frozen=True)
class TokenUsage:
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    thoughts_tokens: int | None = None

    def __post_init__(self):
        for name in (
            "prompt_tokens",
            "completion_tokens",
            "total_tokens",
            "thoughts_tokens",
        ):
            value = getattr(self, name)
            if value is not None and (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < 0
            ):
                raise ValidationError(f"{name} must be a non-negative integer.")


@dataclass(frozen=True)
class ProviderResponse:
    provider: str
    model: str
    content: str
    request_id: str | None = None
    usage: TokenUsage | None = None



def _validate_model_timestamp(value, field_name):
    if not isinstance(value, datetime):
        raise ValidationError(f"{field_name} must be a datetime.")
    try:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValidationError(
                f"{field_name} must be timezone-aware."
            )
    except ValidationError:
        raise
    except Exception:
        raise ValidationError(
            f"{field_name} must have a valid timezone."
        ) from None

def _validate_model_text(
    value,
    field_name,
    max_length,
    *,
    allow_empty=False,
):
    if not isinstance(value, str):
        raise ValidationError(f"{field_name} must be text.")
    if not allow_empty and not value.strip():
        raise ValidationError(f"{field_name} cannot be empty.")
    if len(value) > max_length:
        raise ValidationError(f"{field_name} exceeds allowed limits.")
    if "\x00" in value:
        raise ValidationError(f"{field_name} contains invalid characters.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValidationError(
            f"{field_name} contains invalid text encoding."
        ) from None


@dataclass
class Persona:
    name: str
    instructions: str
    description: str = ""
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)
    identity: str = ""
    personality: str = ""
    communication_style: str = ""
    behavior: str = ""
    expertise: str = ""
    values: str = ""
    appearance: str = ""
    persona_type: str = "custom"

    def __post_init__(self):
        self.validate()
        for name in (
            "name", "instructions", "description", "identity",
            "personality", "communication_style", "behavior", "expertise", "values",
            "appearance",
        ):
            setattr(self, name, getattr(self, name).strip())

    def to_instruction(self):
        sections = (
            ("Identity", self.identity),
            ("Personality", self.personality),
            ("Communication style", self.communication_style),
            ("Behavior", self.behavior),
            ("Expertise", self.expertise),
            ("Values", self.values),
            ("Instructions", self.instructions),
        )
        populated = [
            f"{label}:\\n{value}"
            for label, value in sections
            if value
        ]
        return self.instructions if len(populated) == 1 else "\\n\\n".join(populated)

    def validate(self):
        _validate_model_text(self.name, "Persona name", 80)
        _validate_model_text(self.instructions, "Persona instructions", 8000)
        _validate_model_text(
            self.description, "Persona description", 1000, allow_empty=True
        )
        _validate_model_text(self.id, "Persona ID", 64)
        for name, limit in (
            ("identity", 1000),
            ("personality", 1000),
            ("communication_style", 1000),
            ("behavior", 1000),
            ("expertise", 1000),
            ("values", 1000),
            ("appearance", 1000),
        ):
            _validate_model_text(
                getattr(self, name), f"Persona {name}", limit, allow_empty=True
            )
        if not isinstance(self.persona_type, str) or self.persona_type not in ("system", "custom"):
            raise ValidationError("Invalid Persona type.")
        _validate_model_timestamp(self.created_at, "Persona created_at")
        _validate_model_timestamp(self.updated_at, "Persona updated_at")
        if len(self.to_instruction()) > 8000:
            raise ValidationError("Combined Persona instructions exceed allowed limits.")


@dataclass
class MemoryItem:
    content: str
    id: str = field(default_factory=new_id)
    category: str = "general"
    enabled: bool = True
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self):
        self.validate()
        self.content = self.content.strip()
        self.category = self.category.strip()

    def validate(self):
        _validate_model_text(self.content, "Memory content", 2000)
        _validate_model_text(self.id, "Memory ID", 64)
        _validate_model_text(self.category, "Memory category", 80)
        if type(self.enabled) is not bool:
            raise ValidationError("Memory enabled must be a boolean.")
        _validate_model_timestamp(self.created_at, "Memory created_at")
        _validate_model_timestamp(self.updated_at, "Memory updated_at")
