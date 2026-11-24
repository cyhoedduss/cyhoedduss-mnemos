from ..errors import MemoryError
from ..models import MemoryItem


class MemoryManager:
    """Initial in-memory Smart Memory manager."""

    def __init__(self):
        self._items: dict[str, MemoryItem] = {}
        self._enabled = False

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)

    def add(self, item: MemoryItem) -> MemoryItem:
        if item.id in self._items:
            raise MemoryError("Memory ID already exists.")
        self._items[item.id] = item
        return item

    def get(self, memory_id: str) -> MemoryItem:
        try:
            return self._items[memory_id]
        except KeyError:
            raise MemoryError("Memory not found.") from None

    def list_all(self) -> list[MemoryItem]:
        return list(self._items.values())

    def update(self, memory_id: str, content: str) -> MemoryItem:
        item = self.get(memory_id)
        content = content.strip()
        if not content or len(content) > 2000:
            raise MemoryError("Invalid memory content.")

        item.content = content
        from ..models import utc_now
        item.updated_at = utc_now()
        return item

    def retrieve(self, keyword: str) -> list[MemoryItem]:
        if not self._enabled or not keyword.strip():
            return []

        term = keyword.casefold()
        return [
            item for item in self._items.values()
            if item.enabled and term in item.content.casefold()
        ]

    def delete(self, memory_id: str) -> None:
        self.get(memory_id)
        del self._items[memory_id]
