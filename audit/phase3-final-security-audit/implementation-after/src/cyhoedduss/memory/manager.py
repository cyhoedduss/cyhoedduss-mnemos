from copy import deepcopy

from ..errors import MemoryError, ValidationError
from ..models import MemoryItem, utc_now, _validate_model_text


class MemoryManager:
    """Initial in-memory Smart Memory manager with defensive copies."""

    def __init__(self):
        self._items: dict[str, MemoryItem] = {}
        self._enabled = False

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        if type(enabled) is not bool:
            raise MemoryError("Memory enabled must be a boolean.")
        self._enabled = enabled

    def add(self, item: MemoryItem) -> MemoryItem:
        if not isinstance(item, MemoryItem):
            raise MemoryError("Invalid memory item.")
        try:
            stored = deepcopy(item)
            stored.validate()
        except (ValidationError, TypeError, AttributeError):
            raise MemoryError("Invalid memory data.") from None
        if stored.id in self._items:
            raise MemoryError("Memory ID already exists.")
        self._items[stored.id] = stored
        return deepcopy(stored)

    def get(self, memory_id: str) -> MemoryItem:
        try:
            return deepcopy(self._items[memory_id])
        except (KeyError, TypeError):
            raise MemoryError("Memory not found.") from None

    def list_all(self) -> list[MemoryItem]:
        return deepcopy(list(self._items.values()))

    def update(self, memory_id: str, content: str) -> MemoryItem:
        try:
            item = self._items[memory_id]
        except (KeyError, TypeError):
            raise MemoryError("Memory not found.") from None

        try:
            candidate = MemoryItem(
                content=content,
                id=item.id,
                category=item.category,
                enabled=item.enabled,
                created_at=item.created_at,
                updated_at=utc_now(),
            )
            candidate.validate()
        except (ValidationError, TypeError, AttributeError):
            raise MemoryError("Invalid memory content.") from None

        self._items[memory_id] = candidate
        return deepcopy(candidate)

    def retrieve(self, keyword: str) -> list[MemoryItem]:
        try:
            _validate_model_text(
                keyword, "Memory search keyword", 2000, allow_empty=True
            )
        except ValidationError:
            raise MemoryError("Invalid memory search keyword.") from None

        if not self._enabled or not keyword.strip():
            return []

        term = keyword.casefold()
        return deepcopy([
            item for item in self._items.values()
            if item.enabled and term in item.content.casefold()
        ])

    def delete(self, memory_id: str) -> None:
        self.get(memory_id)
        del self._items[memory_id]
