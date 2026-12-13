from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()

@dataclass(frozen=True)
class MemoryCandidate:
    candidate_id: str
    content: str
    category: str = "general"
    project_id: str | None = None
    source_ref: str | None = None
    confidence: float = 1.0
    created_at: str = field(default_factory=utc_now)
    target_memory_id: str | None = None

@dataclass(frozen=True)
class MemoryRecord:
    memory_id: str
    content: str
    category: str
    project_id: str | None
    source_ref: str | None
    created_at: str
    updated_at: str
    version: int

@dataclass(frozen=True)
class ContextPackage:
    thread_id: str
    project_id: str | None
    recent_messages: tuple[dict[str, Any], ...]
    previous_summary: str | None
    current_topics: tuple[str, ...]
    unresolved_questions: tuple[str, ...]
    relevant_memories: tuple[dict[str, Any], ...]
    project_context: dict[str, Any] | None
    confirmed_decisions: tuple[str, ...]
    pending_tasks: tuple[str, ...]
    continuity_ledger: tuple[dict[str, str], ...]
    estimated_characters: int
