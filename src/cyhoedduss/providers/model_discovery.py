"""Isolated, fail-safe hybrid model discovery with 24h persistent cache.

Phase 4A scope: gemini, openrouter, groq.
Curated priority models stay on top; retired models are dropped from
``verified_active``; newly discovered compatible models are placed in
``new_candidates`` so callers can label them ``[baru]`` without altering defaults.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib.parse import quote

import httpx

from .transport import create_secure_ssl_context

DISCOVERY_CACHE_TTL_SECONDS = 86_400.0  # 24 hours
MAX_CATALOG_PAGES = 20
_PAGINATED = ("gemini", "cloudflare")
SUPPORTED_DISCOVERY_PROVIDERS = frozenset({"gemini", "openrouter", "groq", "zai", "cloudflare"})

_COMMON_EXCLUDED_TOKENS = (
    "embedding",
    "embed",
    "moderation",
    "rerank",
    "whisper",
    "transcribe",
    "asr",
    "stt",
    "tts",
    "audio",
    "video",
    "imagen",
    "image",
    "vision",
    "ocr",
    "lyria",
    "veo",
)

_PROVIDER_EXCLUDED_TOKENS: dict[str, tuple[str, ...]] = {
    "gemini": _COMMON_EXCLUDED_TOKENS + (
        "aqa",
        "robotics",
        "computer-use",
        "learnlm",
        "bison",
        "gecko",
        "tuning",
        "native-audio",
        "nano-banana",
        # Verifikasi cache 25 Des 2026: gemini-live & genie tanpa generateContent (methods: None);
        # antigravity & deep-research mendukung generateContent tapi dikecualikan sebagai model khusus.
        "antigravity",
        "deep-research",
        "gemini-live",
        "genie",
    ),
    "openrouter": _COMMON_EXCLUDED_TOKENS + ("image",),
    "groq": _COMMON_EXCLUDED_TOKENS + (
        "playai",
        "guard",
        "prompt-guard",
        "orpheus",
        "distil-whisper",
    ),
    "zai": _COMMON_EXCLUDED_TOKENS + (
        "cogview",
        "cogvideo",
        "image",
    ),
    "cloudflare": _COMMON_EXCLUDED_TOKENS + (
        "flux",
        "stable-diffusion",
        "dreamshaper",
        "phoenix",
        "image",
        "bge-",
        "clef",
        "guard",
    ),
}

_GEMINI_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000"
_OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
_GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"
_ZAI_MODELS_URL = "https://api.z.ai/api/paas/v4/models"
_CLOUDFLARE_MODELS_URL_TEMPLATE = (
    "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/models/search?per_page=100"
)
_CLOUDFLARE_ACCOUNT_ID_RE = re.compile(r"^[a-fA-F0-9]{16,64}$")


def default_discovery_cache_path() -> Path:
    """Return a user-scoped cache path outside Termux read-only /tmp and repo data/."""
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "cyhoedduss" / "model_discovery_cache.json"


@dataclass(frozen=True)
class DiscoveryResult:
    provider: str
    verified_active: tuple[str, ...]
    new_candidates: tuple[str, ...]
    fetched_at: float
    from_cache: bool = False


def normalize_model_id(provider_id: str, raw_id: str) -> str:
    text = str(raw_id or "").strip()
    if provider_id == "gemini" and text.startswith("models/"):
        return text[len("models/"):]
    return text


def is_compatible_model(
    provider_id: str,
    model_id: str,
    metadata: Mapping[str, Any] | None = None,
) -> bool:
    """Return True if a discovered model fits MNEMOS chat/agent requirements."""
    prov = str(provider_id or "").strip().lower()
    mid = normalize_model_id(prov, model_id)
    if not mid:
        return False
    low = mid.lower()

    if prov == "openrouter":
        if mid.startswith("~"):
            return False
        if low != "openrouter/free" and not low.endswith(":free"):
            return False
        if isinstance(metadata, Mapping):
            arch = metadata.get("architecture")
            if isinstance(arch, Mapping):
                out_mods = arch.get("output_modalities")
                if isinstance(out_mods, (list, tuple)) and out_mods:
                    if set(str(m).lower() for m in out_mods) != {"text"}:
                        return False
                modality = str(arch.get("modality") or "").lower()
                if "->" in modality:
                    out_part = modality.split("->", 1)[1].strip()
                    if out_part and out_part != "text":
                        return False

    if prov == "zai" and "glm-4.6v" in low:
        return False

    excluded = _PROVIDER_EXCLUDED_TOKENS.get(prov, _COMMON_EXCLUDED_TOKENS)
    if any(tok in low for tok in excluded):
        return False

    if prov == "cloudflare" and not (low.startswith("@cf/") or low.startswith("@hf/")):
        return False

    if prov == "cloudflare" and isinstance(metadata, Mapping):
        task = metadata.get("task")
        if isinstance(task, Mapping):
            tname = str(task.get("name") or "").strip().lower()
            if tname and tname != "text generation":
                return False
        elif isinstance(task, str) and task.strip().lower() not in ("", "text generation"):
            return False

    if prov == "gemini" and isinstance(metadata, Mapping):
        methods = metadata.get("supportedGenerationMethods")
        if isinstance(methods, (list, tuple)) and "generateContent" not in methods:
            return False

    return True


def _is_free_tool_candidate(metadata: Mapping[str, Any]) -> bool:
    """OpenRouter: reject new candidates known to be paid or without tools."""
    pricing = metadata.get("pricing")
    if isinstance(pricing, Mapping):
        for key in ("prompt", "completion", "request"):
            try:
                if float(pricing.get(key) or 0) != 0:
                    return False
            except (TypeError, ValueError):
                return False
    params = metadata.get("supported_parameters")
    if isinstance(params, (list, tuple)) and "tools" not in params:
        return False
    return True


def partition_models(
    provider_id: str,
    discovered_items: Sequence[str | Mapping[str, Any]],
    curated_priority: Sequence[str],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Split compatible discovered models into (verified_active, new_candidates)."""
    prov = str(provider_id or "").strip().lower()
    compatible_set: set[str] = set()
    for item in discovered_items:
        if isinstance(item, Mapping):
            raw_id = (
                (item.get("name") or item.get("id") or "")
                if prov == "cloudflare"
                else (item.get("id") or item.get("name") or "")
            )
            meta = item
        else:
            raw_id = str(item)
            meta = None
        norm = normalize_model_id(prov, str(raw_id))
        if is_compatible_model(prov, norm, meta):
            if (
                prov == "openrouter"
                and meta is not None
                and norm not in curated_priority
                and not _is_free_tool_candidate(meta)
            ):
                continue
            compatible_set.add(norm)

    verified_active = tuple(m for m in curated_priority if m in compatible_set)
    curated_set = set(curated_priority)
    new_candidates = tuple(sorted(m for m in compatible_set if m not in curated_set))
    return verified_active, new_candidates


@contextmanager
def cache_lock(path: Path):
    """Antrean antarproses untuk baca-ubah-tulis cache."""
    handle = None
    try:
        import fcntl

        path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(f"{path}.lock", "a")
        fcntl.flock(handle, fcntl.LOCK_EX)
    except (ImportError, OSError):
        pass
    try:
        yield
    finally:
        if handle is not None:
            handle.close()


def load_discovery_cache(cache_path: Path | None = None) -> dict[str, Any]:
    path = cache_path or default_discovery_cache_path()
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_discovery_cache(data: Mapping[str, Any], cache_path: Path | None = None) -> None:
    path = cache_path or default_discovery_cache_path()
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


async def fetch_provider_models(
    provider_id: str,
    credential: str | None = None,
    *,
    account_id: str | None = None,
    timeout: float = 12.0,
    httpx_transport: httpx.AsyncBaseTransport | None = None,
) -> list[dict[str, Any]]:
    """Fetch raw model entries from provider /models endpoint."""
    prov = str(provider_id or "").strip().lower()
    if prov not in SUPPORTED_DISCOVERY_PROVIDERS:
        return []

    if prov == "gemini":
        if not credential:
            return []
        url = _GEMINI_MODELS_URL
        headers = {"x-goog-api-key": credential, "accept": "application/json"}
    elif prov == "openrouter":
        url = _OPENROUTER_MODELS_URL
        headers = {"accept": "application/json"}
        if credential:
            headers["authorization"] = f"Bearer {credential}"
    elif prov == "groq":
        if not credential:
            return []
        url = _GROQ_MODELS_URL
        headers = {"authorization": f"Bearer {credential}", "accept": "application/json"}
    elif prov == "zai":
        if not credential:
            return []
        url = _ZAI_MODELS_URL
        headers = {"authorization": f"Bearer {credential}", "accept": "application/json"}
    elif prov == "cloudflare":
        acct = str(account_id or "").strip()
        if not credential or not _CLOUDFLARE_ACCOUNT_ID_RE.fullmatch(acct):
            return []
        url = _CLOUDFLARE_MODELS_URL_TEMPLATE.format(account_id=acct)
        headers = {"authorization": f"Bearer {credential}", "accept": "application/json"}
    else:
        return []

    async with httpx.AsyncClient(
        verify=create_secure_ssl_context(),
        transport=httpx_transport,
        timeout=timeout,
        follow_redirects=False,
        trust_env=False,
    ) as client:
        collected: list[dict[str, Any]] = []
        page_url = url
        for page in range(1, MAX_CATALOG_PAGES + 1):
            resp = await client.get(page_url, headers=headers)
            if not 200 <= resp.status_code < 300:
                raise RuntimeError(f"{prov} /models HTTP {resp.status_code}")
            payload = resp.json()
            if not isinstance(payload, Mapping):
                return collected
            key = {"gemini": "models", "cloudflare": "result"}.get(prov, "data")
            items = payload.get(key) or []
            collected.extend(dict(i) for i in items if isinstance(i, Mapping))

            if prov == "gemini" and payload.get("nextPageToken"):
                page_url = f"{url}&pageToken={quote(str(payload['nextPageToken']), safe='')}"
            elif prov == "cloudflare" and items:
                info = payload.get("result_info")
                has_more = False
                if isinstance(info, Mapping):
                    total = info.get("total_count")
                    cur_page = info.get("page")
                    per_page = info.get("per_page")
                    if (
                        isinstance(total, int)
                        and isinstance(cur_page, int)
                        and isinstance(per_page, int)
                        and per_page > 0
                    ):
                        has_more = cur_page * per_page < total
                    elif isinstance(per_page, int) and per_page > 0:
                        has_more = len(items) >= per_page
                else:
                    has_more = len(items) >= 100
                if has_more:
                    page_url = f"{url}&page={page + 1}"
                else:
                    return collected
            else:
                return collected
    # Katalog terpotong tidak boleh dipakai untuk menentukan model pensiun.
    raise RuntimeError(f"{prov} /models melebihi {MAX_CATALOG_PAGES} halaman")


async def discover_models_with_cache(
    provider_id: str,
    curated_priority: Sequence[str],
    credential: str | None = None,
    *,
    account_id: str | None = None,
    ttl_seconds: float = DISCOVERY_CACHE_TTL_SECONDS,
    cache_path: Path | None = None,
    force_refresh: bool = False,
    httpx_transport: httpx.AsyncBaseTransport | None = None,
    now_fn=None,
) -> DiscoveryResult | None:
    """Return cached or freshly discovered models; None if unavailable and uncached."""
    prov = str(provider_id or "").strip().lower()
    if prov not in SUPPORTED_DISCOVERY_PROVIDERS:
        return None
    now = float(now_fn() if now_fn is not None else time.time())
    cache = load_discovery_cache(cache_path)
    entry = cache.get(prov) if isinstance(cache.get(prov), Mapping) else None

    if not force_refresh and entry is not None:
        fetched_at = float(entry.get("fetched_at") or 0.0)
        raw_models = entry.get("models")
        if isinstance(raw_models, list) and raw_models and (now - fetched_at) < ttl_seconds:
            verified, new_cands = partition_models(prov, raw_models, curated_priority)
            return DiscoveryResult(
                provider=prov,
                verified_active=verified,
                new_candidates=new_cands,
                fetched_at=fetched_at,
                from_cache=True,
            )

    try:
        items = await fetch_provider_models(
            prov,
            credential,
            account_id=account_id,
            httpx_transport=httpx_transport,
        )
    except Exception:
        items = []

    if items:
        slim = [
            {
                "id": normalize_model_id(prov, str(
                    (it.get("name") or it.get("id"))
                    if prov == "cloudflare"
                    else (it.get("id") or it.get("name"))
                )),
                **(
                    {"supportedGenerationMethods": it["supportedGenerationMethods"]}
                    if "supportedGenerationMethods" in it
                    else {}
                ),
                **(
                    {"task": it["task"]}
                    if prov == "cloudflare" and "task" in it
                    else {}
                ),
                **{
                    key: it[key]
                    for key in ("pricing", "architecture", "supported_parameters")
                    if prov == "openrouter" and key in it
                },
            }
            for it in items
            if (it.get("id") or it.get("name"))
        ]
        with cache_lock(cache_path or default_discovery_cache_path()):
            # Muat ulang: proses lain bisa menulis selama fetch berlangsung.
            cache = load_discovery_cache(cache_path)
            cache[prov] = {"fetched_at": now, "models": slim, "complete": True}
            save_discovery_cache(cache, cache_path)
        from .model_probe import purge_retired_models

        purge_retired_models(
            prov,
            [m["id"] for m in slim],
            cache_path=(
                cache_path.with_name("model_probe_cache.json") if cache_path else None
            ),
            now=now,
        )
        verified, new_cands = partition_models(prov, slim, curated_priority)
        return DiscoveryResult(
            provider=prov,
            verified_active=verified,
            new_candidates=new_cands,
            fetched_at=now,
            from_cache=False,
        )

    if entry is not None and isinstance(entry.get("models"), list) and entry["models"]:
        verified, new_cands = partition_models(prov, entry["models"], curated_priority)
        return DiscoveryResult(
            provider=prov,
            verified_active=verified,
            new_candidates=new_cands,
            fetched_at=float(entry.get("fetched_at") or 0.0),
            from_cache=True,
        )

    return None


def get_cached_verified_models(
    provider_id: str,
    curated_priority: Sequence[str],
    *,
    cache_path: Path | None = None,
) -> tuple[str, ...]:
    """Synchronously filter curated models using the local 24h discovery cache.

    Never performs network I/O and always falls back to ``curated_priority`` if
    the provider is unsupported, the cache is missing/corrupt, or filtering
    would yield an empty tuple.
    """
    fallback = tuple(curated_priority)
    prov = str(provider_id or "").strip().lower()
    if prov not in SUPPORTED_DISCOVERY_PROVIDERS or not fallback:
        return fallback
    cache = load_discovery_cache(cache_path)
    entry = cache.get(prov) if isinstance(cache.get(prov), Mapping) else None
    if entry is None:
        return fallback
    raw_models = entry.get("models")
    if not isinstance(raw_models, list) or not raw_models:
        return fallback
    verified, _ = partition_models(prov, raw_models, fallback)
    return verified if verified else fallback


def get_cached_catalog_ids(
    provider_id: str,
    *,
    cache_path: Path | None = None,
) -> frozenset[str] | None:
    """Semua ID di katalog cache; None berarti tidak bisa dipastikan."""
    prov = str(provider_id or "").strip().lower()
    entry = load_discovery_cache(cache_path).get(prov)
    if not isinstance(entry, Mapping):
        return None
    # Cache lama gemini/cloudflare bisa terpotong atau berisi UUID.
    if prov in _PAGINATED and not entry.get("complete"):
        return None
    models = entry.get("models")
    if not isinstance(models, list):
        return None
    ids = frozenset(
        normalize_model_id(prov, str(m.get("id") or ""))
        for m in models
        if isinstance(m, Mapping) and m.get("id")
    )
    return ids or None


def get_cached_new_candidates(
    provider_id: str,
    curated_priority: Sequence[str],
    *,
    cache_path: Path | None = None,
) -> tuple[str, ...]:
    """Synchronously return discovered compatible models not in curated_priority.

    Never performs network I/O and returns an empty tuple if the provider is
    unsupported or the cache is missing/corrupt/empty.
    """
    prov = str(provider_id or "").strip().lower()
    if prov not in SUPPORTED_DISCOVERY_PROVIDERS:
        return ()
    cache = load_discovery_cache(cache_path)
    entry = cache.get(prov) if isinstance(cache.get(prov), Mapping) else None
    if entry is None:
        return ()
    raw_models = entry.get("models")
    if not isinstance(raw_models, list) or not raw_models:
        return ()
    _, new_cands = partition_models(prov, raw_models, tuple(curated_priority))
    return new_cands
