"""Isolated, fail-closed probe & passive reputation cache for candidate models.

Stores per-(provider, model) verification status in a user-scoped JSON file
(``~/.config/cyhoedduss/model_probe_cache.json``) outside Termux read-only
``/tmp`` and repository ``data/``.

Status lifecycle (never alters ``default_model`` or curated defaults):
- ``untested`` / absent: behaves identically to baseline MNEMOS.
- ``chat_only``: chat smoke test passed, tool calling not confirmed.
- ``promoted``: both chat AND tool calling confirmed (manual probe or real use).
- ``preferred`` (``[utama]``): ``promoted`` + >=10 successes, >=2 tool OK,
  >=95% non-429 success rate -> placed ahead of curated fallbacks in
  ``_fallback_models_for()`` only.
- ``failed``: permanent error or >=3 consecutive non-429 failures (auto-demoted).

Rate-limit (HTTP 429) responses never penalize reputation or demote a model.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

from .model_discovery import SUPPORTED_DISCOVERY_PROVIDERS, normalize_model_id

PROMOTED_TTL_SECONDS = 7 * 86_400.0   # 7 days
CHAT_ONLY_TTL_SECONDS = 3 * 86_400.0  # 3 days
FAILED_TTL_SECONDS = 86_400.0         # 24 hours

PREFERRED_MIN_SUCCESSES = 10
PREFERRED_MIN_TOOL_OK = 2
PREFERRED_MIN_SUCCESS_RATE = 0.95
DEMOTE_CONSECUTIVE_FAILURES = 3

_TTL_BY_STATUS = {
    "preferred": PROMOTED_TTL_SECONDS,
    "promoted": PROMOTED_TTL_SECONDS,
    "chat_only": CHAT_ONLY_TTL_SECONDS,
    "failed": FAILED_TTL_SECONDS,
}


def default_probe_cache_path() -> Path:
    """Return a user-scoped probe cache path outside Termux /tmp and repo data/."""
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "cyhoedduss" / "model_probe_cache.json"


def load_probe_cache(cache_path: Path | None = None) -> dict[str, dict[str, dict[str, Any]]]:
    path = cache_path or default_probe_cache_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        return data
    except Exception:
        return {}


def save_probe_cache(data: Mapping[str, Any], cache_path: Path | None = None) -> None:
    path = cache_path or default_probe_cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_name(path.name + ".tmp")
        tmp_path.write_text(
            json.dumps(dict(data), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp_path, path)
    except Exception:
        return


def _compute_success_rate(entry: Mapping[str, Any]) -> float:
    ok = int(entry.get("success_count") or 0)
    fail = int(entry.get("failure_count") or 0)
    total = ok + fail
    if total <= 0:
        return 0.0
    return ok / total


def _is_expired(entry: Mapping[str, Any], now: float) -> bool:
    status = str(entry.get("status") or "")
    ttl = _TTL_BY_STATUS.get(status, FAILED_TTL_SECONDS)
    updated_at = float(entry.get("updated_at") or entry.get("probed_at") or 0.0)
    if updated_at <= 0.0:
        return True
    return (now - updated_at) >= ttl


def _resolve_status(entry: Mapping[str, Any]) -> str:
    if int(entry.get("consecutive_failures") or 0) >= DEMOTE_CONSECUTIVE_FAILURES:
        return "failed"
    chat_ok = bool(entry.get("chat_ok"))
    tool_ok = bool(entry.get("tool_ok"))
    if chat_ok and tool_ok:
        if (
            int(entry.get("success_count") or 0) >= PREFERRED_MIN_SUCCESSES
            and int(entry.get("tool_ok_count") or 0) >= PREFERRED_MIN_TOOL_OK
            and _compute_success_rate(entry) >= PREFERRED_MIN_SUCCESS_RATE
        ):
            return "preferred"
        return "promoted"
    if chat_ok:
        return "chat_only"
    return "untested"


def get_probe_entry(
    provider_id: str,
    model_id: str,
    *,
    cache_path: Path | None = None,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Return active (non-expired) probe entry for (provider, model), else None."""
    prov = str(provider_id or "").strip().lower()
    if prov not in SUPPORTED_DISCOVERY_PROVIDERS:
        return None
    mid = normalize_model_id(prov, model_id)
    if not mid:
        return None
    cache = load_probe_cache(cache_path)
    prov_map = cache.get(prov)
    if not isinstance(prov_map, Mapping):
        return None
    entry = prov_map.get(mid)
    if not isinstance(entry, Mapping):
        return None
    ts = float(now if now is not None else time.time())
    if _is_expired(entry, ts):
        return None
    return dict(entry)


def get_promoted_models(
    provider_id: str,
    *,
    exclude: Sequence[str] = (),
    cache_path: Path | None = None,
    now: float | None = None,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return ``(preferred_models, promoted_models)`` still within TTL.

    Both tuples are sorted deterministically by (higher success_rate,
    higher success_count, lower latency_ms, alphabetical model_id).
    Never performs network I/O and returns ``((), ())`` on missing/corrupt cache.
    """
    prov = str(provider_id or "").strip().lower()
    if prov not in SUPPORTED_DISCOVERY_PROVIDERS:
        return (), ()
    cache = load_probe_cache(cache_path)
    prov_map = cache.get(prov)
    if not isinstance(prov_map, Mapping):
        return (), ()
    ts = float(now if now is not None else time.time())
    excluded = {normalize_model_id(prov, m) for m in exclude}
    preferred: list[tuple[tuple[float, int, float, str], str]] = []
    promoted: list[tuple[tuple[float, int, float, str], str]] = []

    for raw_id, entry in prov_map.items():
        if not isinstance(entry, Mapping):
            continue
        mid = normalize_model_id(prov, str(raw_id))
        if not mid or mid in excluded:
            continue
        if _is_expired(entry, ts):
            continue
        status = str(entry.get("status") or "")
        latency = float(entry.get("latency_ms") if entry.get("latency_ms") is not None else 999_999.0)
        sort_key = (
            -_compute_success_rate(entry),
            -int(entry.get("success_count") or 0),
            latency,
            mid,
        )
        if status == "preferred":
            preferred.append((sort_key, mid))
        elif status == "promoted":
            promoted.append((sort_key, mid))

    preferred.sort(key=lambda item: item[0])
    promoted.sort(key=lambda item: item[0])
    return tuple(m for _, m in preferred), tuple(m for _, m in promoted)


def record_probe_result(
    provider_id: str,
    model_id: str,
    *,
    chat_ok: bool,
    tool_ok: bool,
    latency_ms: int | None = None,
    reason: str = "",
    rate_limited: bool = False,
    cache_path: Path | None = None,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Persist a manual probe result. Rate-limited probes do not overwrite status."""
    prov = str(provider_id or "").strip().lower()
    if prov not in SUPPORTED_DISCOVERY_PROVIDERS:
        return None
    mid = normalize_model_id(prov, model_id)
    if not mid:
        return None
    ts = float(now if now is not None else time.time())
    cache = load_probe_cache(cache_path)
    prov_map = cache.setdefault(prov, {})
    if not isinstance(prov_map, dict):
        prov_map = {}
        cache[prov] = prov_map
    existing = prov_map.get(mid)
    entry = dict(existing) if isinstance(existing, Mapping) else {}

    if rate_limited:
        # Preserve existing verified status; HTTP 429 never demotes a model.
        return entry or None

    entry["chat_ok"] = bool(chat_ok)
    entry["tool_ok"] = bool(chat_ok and tool_ok)
    entry["probed_at"] = ts
    entry["updated_at"] = ts
    if latency_ms is not None:
        entry["latency_ms"] = max(0, int(latency_ms))
    if reason:
        entry["reason"] = str(reason)[:120]

    if chat_ok:
        entry["consecutive_failures"] = 0
        entry["success_count"] = max(1, int(entry.get("success_count") or 0))
        if tool_ok:
            entry["tool_ok_count"] = max(1, int(entry.get("tool_ok_count") or 0))
    else:
        entry["consecutive_failures"] = DEMOTE_CONSECUTIVE_FAILURES
        entry["failure_count"] = int(entry.get("failure_count") or 0) + 1

    entry["status"] = _resolve_status(entry)
    prov_map[mid] = entry
    save_probe_cache(cache, cache_path)
    return dict(entry)


def record_usage_outcome(
    provider_id: str,
    model_id: str,
    *,
    chat_ok: bool,
    tool_ok: bool = False,
    rate_limited: bool = False,
    reason: str = "",
    cache_path: Path | None = None,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Passively update reputation from real conversation/tool-call outcomes.

    HTTP 429 (``rate_limited=True``) is ignored so quota throttling never
    penalizes or demotes a working model.
    """
    prov = str(provider_id or "").strip().lower()
    if prov not in SUPPORTED_DISCOVERY_PROVIDERS:
        return None
    mid = normalize_model_id(prov, model_id)
    if not mid:
        return None
    cache = load_probe_cache(cache_path)
    prov_map = cache.get(prov)
    existing = prov_map.get(mid) if isinstance(prov_map, Mapping) else None
    if rate_limited:
        return dict(existing) if isinstance(existing, Mapping) else None

    if not isinstance(prov_map, dict):
        prov_map = {}
        cache[prov] = prov_map
    entry = dict(existing) if isinstance(existing, Mapping) else {}
    ts = float(now if now is not None else time.time())
    entry["updated_at"] = ts
    entry.setdefault("probed_at", ts)
    if reason:
        entry["reason"] = str(reason)[:120]

    if tool_ok:
        entry["tool_ok"] = True
        entry["tool_ok_count"] = int(entry.get("tool_ok_count") or 0) + 1
    if chat_ok:
        entry["chat_ok"] = True
        entry["success_count"] = int(entry.get("success_count") or 0) + 1
        entry["consecutive_failures"] = 0
    elif not tool_ok:
        entry["failure_count"] = int(entry.get("failure_count") or 0) + 1
        entry["consecutive_failures"] = int(entry.get("consecutive_failures") or 0) + 1

    entry["status"] = _resolve_status(entry)
    prov_map[mid] = entry
    save_probe_cache(cache, cache_path)
    return dict(entry)
