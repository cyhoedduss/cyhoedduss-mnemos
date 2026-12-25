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

import functools
import json
import math
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

from .model_discovery import (
    SUPPORTED_DISCOVERY_PROVIDERS,
    cache_lock,
    normalize_model_id,
)

PROMOTED_TTL_SECONDS = 7 * 86_400.0   # 7 days
CHAT_ONLY_TTL_SECONDS = 3 * 86_400.0  # 3 days
FAILED_TTL_SECONDS = 7 * 86_400.0     # 7 days

PREFERRED_MIN_SUCCESSES = 10
PREFERRED_MIN_TOOL_OK = 2
PREFERRED_MIN_SUCCESS_RATE = 0.95
DEMOTE_CONSECUTIVE_FAILURES = 3
DEMOTE_MIN_FAILURE_DAYS = 1
RETIRED_PURGE_SECONDS = 30 * 86_400.0
# Only these count as real failures; busy, timeout, 429, 5xx never do.
_PERMANENT_REASONS = ("provider_rejected", "http_404", "http_410")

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


_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")


def _safe_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return parsed if parsed >= 0 else default


def _safe_float(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def _sanitize_reason(reason: Any) -> str:
    text = _CTRL_RE.sub(" ", str(reason or "")).strip()
    return text[:120]


def save_probe_cache(data: Mapping[str, Any], cache_path: Path | None = None) -> None:
    path = cache_path or default_probe_cache_path()
    tmp_name: str | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            pass
        payload = json.dumps(dict(data), ensure_ascii=False, indent=2)
        fd, tmp_name = tempfile.mkstemp(
            prefix=path.name + ".",
            suffix=".tmp",
            dir=str(path.parent),
        )
        try:
            os.fchmod(fd, 0o600)
        except (AttributeError, OSError):
            pass
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:
                pass
        os.replace(tmp_name, path)
        tmp_name = None
    except Exception:
        if tmp_name:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
        return


def _locked(func):
    @functools.wraps(func)
    def wrapper(*args, cache_path: Path | None = None, **kwargs):
        with cache_lock(cache_path or default_probe_cache_path()):
            return func(*args, cache_path=cache_path, **kwargs)

    return wrapper


def _compute_success_rate(entry: Mapping[str, Any]) -> float:
    ok = _safe_int(entry.get("success_count"), 0)
    fail = _safe_int(entry.get("failure_count"), 0)
    total = ok + fail
    if total <= 0:
        return 0.0
    return ok / total


def _is_expired(entry: Mapping[str, Any], now: float) -> bool:
    status = str(entry.get("status") or "")
    ttl = _TTL_BY_STATUS.get(status, FAILED_TTL_SECONDS)
    updated_at = _safe_float(entry.get("updated_at") or entry.get("probed_at"), 0.0)
    if updated_at <= 0.0:
        return True
    if status in ("promoted", "preferred"):
        return False
    return (now - updated_at) >= ttl


def _count_failure(entry: dict[str, Any], ts: float) -> None:
    entry["failure_count"] = _safe_int(entry.get("failure_count"), 0) + 1
    entry["consecutive_failures"] = _safe_int(entry.get("consecutive_failures"), 0) + 1
    days = entry.get("failure_days")
    days = list(days) if isinstance(days, list) else []
    day = int(ts // 86_400)
    if day not in days:
        days.append(day)
    entry["failure_days"] = days[-DEMOTE_MIN_FAILURE_DAYS:]


def _clear_failures(entry: dict[str, Any]) -> None:
    entry["consecutive_failures"] = 0
    entry.pop("failure_days", None)


def _resolve_status(entry: Mapping[str, Any]) -> str:
    days = entry.get("failure_days")
    if (
        _safe_int(entry.get("consecutive_failures"), 0) >= DEMOTE_CONSECUTIVE_FAILURES
        and isinstance(days, list)
        and len(days) >= DEMOTE_MIN_FAILURE_DAYS
    ):
        return "failed"
    chat_ok = bool(entry.get("chat_ok"))
    tool_ok = bool(entry.get("tool_ok"))
    if chat_ok and tool_ok:
        if (
            _safe_int(entry.get("success_count"), 0) >= PREFERRED_MIN_SUCCESSES
            and _safe_int(entry.get("tool_ok_count"), 0) >= PREFERRED_MIN_TOOL_OK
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
        raw_lat = entry.get("latency_ms")
        latency = _safe_float(raw_lat, 999_999.0) if raw_lat is not None else 999_999.0
        sort_key = (
            -_compute_success_rate(entry),
            -_safe_int(entry.get("success_count"), 0),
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


@_locked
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

    if rate_limited or (not chat_ok and reason not in _PERMANENT_REASONS):
        # Temporary trouble never changes the stored status.
        return entry or None

    prev_tool_ok = bool(entry.get("tool_ok"))
    preserve_tool = prev_tool_ok
    if chat_ok:
        entry["chat_ok"] = True
        entry["tool_ok"] = bool(tool_ok or preserve_tool)
    entry["probed_at"] = ts
    entry["updated_at"] = ts
    if latency_ms is not None:
        entry["latency_ms"] = max(0, _safe_int(latency_ms, 0))
    if reason:
        entry["reason"] = _sanitize_reason(reason)

    if chat_ok:
        _clear_failures(entry)
        entry["success_count"] = max(1, _safe_int(entry.get("success_count"), 0))
        if tool_ok:
            entry["tool_ok_count"] = max(1, _safe_int(entry.get("tool_ok_count"), 0))
    else:
        _count_failure(entry, ts)

    entry["status"] = _resolve_status(entry)
    prov_map[mid] = entry
    save_probe_cache(cache, cache_path)
    return dict(entry)


@_locked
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
    if rate_limited or (
        not (chat_ok or tool_ok) and reason not in _PERMANENT_REASONS
    ):
        return dict(existing) if isinstance(existing, Mapping) else None

    if not isinstance(prov_map, dict):
        prov_map = {}
        cache[prov] = prov_map
    entry = dict(existing) if isinstance(existing, Mapping) else {}
    ts = float(now if now is not None else time.time())
    entry["updated_at"] = ts
    entry.setdefault("probed_at", ts)
    if reason:
        entry["reason"] = _sanitize_reason(reason)

    if tool_ok:
        entry["tool_ok"] = True
        entry["tool_ok_count"] = _safe_int(entry.get("tool_ok_count"), 0) + 1
    if chat_ok:
        entry["chat_ok"] = True
        entry["success_count"] = _safe_int(entry.get("success_count"), 0) + 1
    if chat_ok or tool_ok:
        _clear_failures(entry)
    else:
        _count_failure(entry, ts)

    entry["status"] = _resolve_status(entry)
    prov_map[mid] = entry
    save_probe_cache(cache, cache_path)
    return dict(entry)


@_locked
def purge_retired_models(
    provider_id: str,
    catalog_ids: Sequence[str],
    *,
    cache_path: Path | None = None,
    now: float | None = None,
) -> None:
    """Drop history of models missing from the catalog for 30 days."""
    prov = str(provider_id or "").strip().lower()
    cache = load_probe_cache(cache_path)
    prov_map = cache.get(prov)
    if not isinstance(prov_map, dict) or not catalog_ids:
        return
    ts = float(now if now is not None else time.time())
    listed = {normalize_model_id(prov, m) for m in catalog_ids}
    changed = False
    for mid in list(prov_map):
        entry = prov_map[mid]
        if not isinstance(entry, dict):
            continue
        if mid in listed:
            changed = entry.pop("missing_since", None) is not None or changed
            continue
        since = _safe_float(entry.get("missing_since"), 0.0)
        if since <= 0.0:
            entry["missing_since"] = ts
            changed = True
        elif ts - since >= RETIRED_PURGE_SECONDS:
            del prov_map[mid]
            changed = True
    if changed:
        save_probe_cache(cache, cache_path)
