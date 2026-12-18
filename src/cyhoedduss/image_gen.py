"""Decoupled image generation helpers (Cloudflare Workers AI + AI Horde)."""

from __future__ import annotations

import asyncio
import base64
import io
import re
from typing import Any

import httpx

from .errors import ProviderError
from .providers.transport import create_secure_ssl_context
from .web_search import _is_safe_public_url

CF_IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"
AIHORDE_BASE_URL = "https://stablehorde.net/api/v2"
DEFAULT_AIHORDE_KEY = "0000000000"
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB


def _slugify(text: str, *, max_len: int = 36) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")
    return (slug[:max_len].strip("_") or "gambar")


async def generate_image_cloudflare(
    prompt: str,
    api_key: str,
    account_id: str,
    *,
    model: str = CF_IMAGE_MODEL,
    timeout: float = 45.0,
    httpx_transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[bytes, str]:
    """Generate an image via Cloudflare Workers AI and return (bytes, ext)."""
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id.strip()}/ai/run/{model}"
    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(
            verify=create_secure_ssl_context(),
            transport=httpx_transport,
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            res = await client.post(url, headers=headers, json={"prompt": prompt})
    except httpx.TimeoutException:
        raise ProviderError("Cloudflare Image Gen melewati batas waktu.") from None
    except Exception:
        raise ProviderError("Gagal terhubung ke Cloudflare Image Gen.") from None

    if res.status_code != 200:
        raise ProviderError(
            f"Cloudflare Image Gen mengembalikan HTTP {res.status_code}."
        )

    ctype = (res.headers.get("content-type") or "").lower()
    if "application/json" in ctype:
        data = res.json()
        b64 = (
            data.get("result", {}).get("image")
            if isinstance(data, dict) and isinstance(data.get("result"), dict)
            else None
        )
        if not b64:
            raise ProviderError("Respons JSON Cloudflare Image Gen tidak berisi gambar.")
        return base64.b64decode(b64), ".jpg"

    ext = ".png" if "png" in ctype else ".jpg"
    return res.content, ext


async def generate_image_aihorde(
    prompt: str,
    *,
    api_key: str = DEFAULT_AIHORDE_KEY,
    timeout: float = 90.0,
    poll_interval: float = 4.0,
    httpx_transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[bytes, str]:
    """Generate an image via AI Horde (free community fallback)."""
    headers = {
        "apikey": (api_key or DEFAULT_AIHORDE_KEY).strip(),
        "Content-Type": "application/json",
        "Client-Agent": "CYHOEDDUSS-MNEMOS:2.3:termux",
    }
    payload = {
        "prompt": prompt,
        "params": {"width": 512, "height": 512, "steps": 20},
        "nsfw": False,
        "r2": True,
    }
    try:
        async with httpx.AsyncClient(
            verify=create_secure_ssl_context(),
            transport=httpx_transport,
            timeout=30.0,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            submit = await client.post(
                f"{AIHORDE_BASE_URL}/generate/async",
                headers=headers,
                json=payload,
            )
            if submit.status_code not in (200, 202):
                raise ProviderError(
                    f"AI Horde Image Gen mengembalikan HTTP {submit.status_code}."
                )
            job_id = submit.json().get("id")
            if not job_id:
                raise ProviderError("AI Horde tidak mengembalikan ID antrean.")

            elapsed = 0.0
            while elapsed < timeout:
                await asyncio.sleep(poll_interval)
                elapsed += poll_interval
                status = await client.get(
                    f"{AIHORDE_BASE_URL}/generate/status/{job_id}",
                    headers=headers,
                )
                if status.status_code != 200:
                    continue
                sdata = status.json()
                if sdata.get("done"):
                    gens = sdata.get("generations") or []
                    if not gens:
                        raise ProviderError("AI Horde selesai tanpa hasil gambar.")
                    raw_img = str(gens[0].get("img") or "").strip()
                    if raw_img.startswith("https://"):
                        if not _is_safe_public_url(raw_img):
                            raise ProviderError(
                                "URL gambar dari AI Horde tidak aman atau mengarah ke jaringan internal."
                            )
                        async with client.stream("GET", raw_img) as img_res:
                            if img_res.status_code != 200:
                                raise ProviderError(
                                    f"Gagal mengunduh hasil AI Horde (HTTP {img_res.status_code})."
                                )
                            chunks = []
                            total = 0
                            async for chunk in img_res.aiter_bytes():
                                total += len(chunk)
                                if total > MAX_IMAGE_BYTES:
                                    raise ProviderError(
                                        "Ukuran gambar dari AI Horde melebihi batas maksimal 10 MB."
                                    )
                                chunks.append(chunk)
                            return b"".join(chunks), ".webp"
                    if len(raw_img) > (MAX_IMAGE_BYTES * 4) // 3 + 4:
                        raise ProviderError(
                            "Ukuran gambar base64 dari AI Horde melebihi batas maksimal 10 MB."
                        )
                    decoded = base64.b64decode(raw_img)
                    if len(decoded) > MAX_IMAGE_BYTES:
                        raise ProviderError(
                            "Ukuran gambar dari AI Horde melebihi batas maksimal 10 MB."
                        )
                    return decoded, ".webp"
            raise ProviderError("Antrean AI Horde melewati batas waktu.")
    except ProviderError:
        raise
    except Exception:
        raise ProviderError("Gagal terhubung ke AI Horde Image Gen.") from None


async def generate_and_save_image(
    prompt: str,
    *,
    vault: Any = None,
    file_storage: Any = None,
    filename_hint: str = "",
) -> dict[str, Any]:
    """Generate an image using Cloudflare (if configured) or AI Horde and save it."""
    cleaned_prompt = str(prompt or "").strip()
    if not cleaned_prompt:
        raise ProviderError("Prompt gambar tidak boleh kosong.")
    if file_storage is None:
        raise ProviderError("Storage belum siap untuk menyimpan gambar.")

    cf_key = None
    cf_acc = None
    horde_key = DEFAULT_AIHORDE_KEY
    if vault is not None and getattr(vault, "is_unlocked", False):
        if hasattr(vault, "get_cloudflare_credentials"):
            try:
                cf_creds = vault.get_cloudflare_credentials()
                if isinstance(cf_creds, dict):
                    cf_acc = cf_creds.get("account_id")
                    cf_key = cf_creds.get("api_token")
            except Exception:
                cf_acc = None
                cf_key = None
        try:
            vk = vault.get("aihorde")
            if vk:
                horde_key = vk
        except Exception:
            pass

    errors = []
    img_bytes = None
    ext = ".png"
    used_provider = ""

    if cf_key and cf_acc:
        try:
            img_bytes, ext = await generate_image_cloudflare(
                cleaned_prompt, cf_key, cf_acc
            )
            used_provider = "cloudflare"
        except Exception as exc:
            errors.append(f"cloudflare: {exc}")

    if img_bytes is None:
        try:
            img_bytes, ext = await generate_image_aihorde(
                cleaned_prompt, api_key=horde_key
            )
            used_provider = "aihorde"
        except Exception as exc:
            errors.append(f"aihorde: {exc}")

    if img_bytes is None:
        raise ProviderError(
            "Semua provider gambar gagal (" + " | ".join(errors) + ")."
        )

    slug = _slugify(filename_hint or cleaned_prompt)
    rel_name = f"generated/{slug}{ext}"
    saved = file_storage.save_stream(
        rel_name,
        io.BytesIO(img_bytes),
        content_length=len(img_bytes),
    )
    saved_name = saved.get("name") or rel_name
    return {
        "name": saved_name,
        "provider": used_provider,
        "size": len(img_bytes),
    }
