"""Single source of truth for per-provider/model token and concurrency profiles."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping


@dataclass(frozen=True)
class ProviderProfile:
    provider_id: str
    max_tool_output_chars: int = 6_000
    max_working_chars: int = 24_000
    tool_output_limits: Mapping[str, int] | None = None
    max_calls_per_step: int = 8
    history_compact_threshold: int = 20_000
    history_compact_item_chars: int = 1_200
    preflight_token_limit: int | None = None
    task_token_budget: int | None = None
    max_parallel_subagents: int = 2
    tpm_limit: int | None = None
    rpm_limit: int | None = None


_DEFAULT_PROFILE = ProviderProfile(provider_id="default")

_PROVIDER_PROFILES: dict[str, ProviderProfile] = {
    "groq": ProviderProfile(
        provider_id="groq",
        max_tool_output_chars=4_000,
        max_working_chars=8_000,
        tool_output_limits={"web_search": 1_800, "read_url": 1_800},
        max_calls_per_step=4,
        history_compact_threshold=10_000,
        history_compact_item_chars=500,
        preflight_token_limit=4_500,
        task_token_budget=16_000,
        max_parallel_subagents=1,
        tpm_limit=8_000,
        rpm_limit=30,
    ),
    "cloudflare": ProviderProfile(
        provider_id="cloudflare",
        preflight_token_limit=6_000,
        task_token_budget=28_000,
        max_parallel_subagents=2,
    ),
    "gemini": ProviderProfile(
        provider_id="gemini",
        max_parallel_subagents=4,
    ),
}


def get_provider_profile(provider_id: str | None, model: str | None = None) -> ProviderProfile:
    pid = str(provider_id or "").strip().lower()
    base = _PROVIDER_PROFILES.get(pid)
    return base if base is not None else ProviderProfile(provider_id=pid or "default")
