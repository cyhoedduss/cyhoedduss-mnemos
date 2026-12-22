"""Security hardening regression tests for CYHOEDDUSS-MNEMOS v2.8.2."""

from __future__ import annotations

import asyncio
import json
import os
import stat
from pathlib import Path

import httpx

from cyhoedduss.agent_tools import _is_sensitive_path, build_readonly_agent_registry
from cyhoedduss.app import NexusApplication
from cyhoedduss.providers import model_discovery, model_probe
from cyhoedduss.providers.permissions import ProviderPermissionManager
from cyhoedduss.storage.file_storage import FileStorageManager


def test_fetch_provider_models_routes_zai_and_cloudflare_without_leaking_to_groq():
    seen_requests: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append((str(request.url), request.headers.get("authorization", "")))
        if "api.z.ai" in str(request.url):
            return httpx.Response(200, json={"data": [{"id": "glm-4.5-flash"}]})
        if "api.cloudflare.com" in str(request.url):
            return httpx.Response(
                200,
                json={"result": [{"id": "@cf/meta/llama-3.1-8b-instruct", "task": {"name": "Text Generation"}}]},
            )
        if "api.groq.com" in str(request.url):
            return httpx.Response(200, json={"data": [{"id": "llama-3.3-70b-versatile"}]})
        return httpx.Response(404, json={})

    transport = httpx.MockTransport(handler)
    valid_acct = "0123456789abcdef0123456789abcdef"

    zai_items = asyncio.run(
        model_discovery.fetch_provider_models("zai", "zai-secret-key", httpx_transport=transport)
    )
    cf_items = asyncio.run(
        model_discovery.fetch_provider_models(
            "cloudflare",
            "cf-secret-token",
            account_id=valid_acct,
            httpx_transport=transport,
        )
    )
    groq_items = asyncio.run(
        model_discovery.fetch_provider_models("groq", "groq-secret-key", httpx_transport=transport)
    )
    invalid_cf_items = asyncio.run(
        model_discovery.fetch_provider_models(
            "cloudflare",
            "cf-secret-token",
            account_id="../evil/path",
            httpx_transport=transport,
        )
    )

    assert [i["id"] for i in zai_items] == ["glm-4.5-flash"]
    assert [i["id"] for i in cf_items] == ["@cf/meta/llama-3.1-8b-instruct"]
    assert [i["id"] for i in groq_items] == ["llama-3.3-70b-versatile"]
    assert invalid_cf_items == []

    for url, auth in seen_requests:
        if "zai-secret-key" in auth:
            assert url == model_discovery._ZAI_MODELS_URL
        if "cf-secret-token" in auth:
            assert url == model_discovery._CLOUDFLARE_MODELS_URL_TEMPLATE.format(account_id=valid_acct)
        if "groq-secret-key" in auth:
            assert url == model_discovery._GROQ_MODELS_URL


def test_cache_files_written_with_private_permissions(tmp_path: Path):
    cfg_dir = tmp_path / "cyhoedduss"
    disc_path = cfg_dir / "model_discovery_cache.json"
    probe_path = cfg_dir / "model_probe_cache.json"

    model_discovery.save_discovery_cache({"openrouter": {"fetched_at": 1.0, "models": []}}, disc_path)
    model_probe.save_probe_cache({"openrouter": {}}, probe_path)

    if os.name == "posix":
        assert stat.S_IMODE(cfg_dir.stat().st_mode) == 0o700
        assert stat.S_IMODE(disc_path.stat().st_mode) == 0o600
        assert stat.S_IMODE(probe_path.stat().st_mode) == 0o600


def test_model_probe_handles_corrupt_numeric_fields_fail_closed(tmp_path: Path):
    probe_path = tmp_path / "model_probe_cache.json"
    probe_path.write_text(
        json.dumps(
            {
                "openrouter": {
                    "bad/model:free": {
                        "status": "promoted",
                        "chat_ok": True,
                        "tool_ok": True,
                        "updated_at": "not-a-float",
                        "success_count": "NaN",
                        "failure_count": None,
                        "consecutive_failures": "oops",
                        "latency_ms": "slow",
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    preferred, promoted = model_probe.get_promoted_models("openrouter", cache_path=probe_path, now=1000.0)
    assert preferred == ()
    assert promoted == ()
    assert model_probe.get_probe_entry("openrouter", "bad/model:free", cache_path=probe_path, now=1000.0) is None

    entry = model_probe.record_probe_result(
        "openrouter",
        "bad/model:free",
        chat_ok=True,
        tool_ok=True,
        reason="line1\nline2\x00ok",
        cache_path=probe_path,
        now=1000.0,
    )
    assert entry is not None
    assert entry["status"] == "promoted"
    assert "\n" not in entry["reason"]
    assert "\x00" not in entry["reason"]


def test_rate_limit_and_error_classification_helpers():
    class FakeErr(Exception):
        def __init__(self, msg: str, status_code: int | None = None):
            super().__init__(msg)
            self.status_code = status_code

    assert NexusApplication._is_rate_limit_error(FakeErr("RESOURCE_EXHAUSTED"))
    assert NexusApplication._is_rate_limit_error(FakeErr("rate_limited by upstream"))
    assert NexusApplication._is_rate_limit_error(FakeErr("too many", status_code=429))
    assert not NexusApplication._is_rate_limit_error(FakeErr("bad request", status_code=400))

    secret_err = FakeErr("Authorization: Bearer sk-super-secret", status_code=401)
    assert NexusApplication._classify_probe_error(secret_err) == "http_401"
    assert "sk-super-secret" not in NexusApplication._classify_probe_error(secret_err)


def test_history_search_optional_permission_gating_and_sensitive_cache_paths(tmp_path: Path):
    assert _is_sensitive_path(Path("model_probe_cache.json"))
    assert _is_sensitive_path(Path("model_discovery_cache.json"))

    class DummyVault:
        is_unlocked = True

    class DummyHistory:
        def search_messages(self, query: str, limit: int = 8):
            return [{"session_title": "S1", "role": "user", "content": f"found:{query}"}]

    perms = ProviderPermissionManager()
    assert "history" in ProviderPermissionManager.ALLOWED_PERMISSIONS

    reg_default = build_readonly_agent_registry(
        selected_provider="groq",
        vault=DummyVault(),
        history_manager=DummyHistory(),
        permission_manager=perms,
        workspace_root=tmp_path,
    )
    out_default = reg_default.get("history_search").handler({"query": "port"})
    assert isinstance(out_default, list) and out_default[0]["content"] == "found:port"

    reg_strict = build_readonly_agent_registry(
        selected_provider="groq",
        vault=DummyVault(),
        history_manager=DummyHistory(),
        permission_manager=perms,
        workspace_root=tmp_path,
        require_history_permission=True,
    )
    denied = reg_strict.get("history_search").handler({"query": "port"})
    assert isinstance(denied, str) and "belum diaktifkan" in denied

    perms.set_permission("groq", "history", True)
    allowed = reg_strict.get("history_search").handler({"query": "port"})
    assert isinstance(allowed, list) and allowed[0]["content"] == "found:port"


def test_workspace_read_rejects_oversized_file(tmp_path: Path):
    big = tmp_path / "big.txt"
    big.write_bytes(b"a" * (2 * 1024 * 1024 + 10))
    reg = build_readonly_agent_registry(workspace_root=tmp_path)
    result = reg.get("read_workspace_file").handler({"path": "big.txt"})
    assert "terlalu besar" in result.lower()


def test_python_sandbox_blocks_dev_traversal_and_dns(tmp_path: Path):
    storage = FileStorageManager(tmp_path / "storage")
    root = storage.ensure_ready()
    script = root / "check_sandbox.py"
    script.write_text(
        "import os, socket\n"
        "try:\n"
        "    open('/dev/' + 'zero', 'r')\n"
        "    print('DEV_FAIL')\n"
        "except PermissionError:\n"
        "    print('DEV_OK')\n"
        "try:\n"
        "    socket.getaddrinfo('example.com', 80)\n"
        "    print('DNS_FAIL')\n"
        "except PermissionError:\n"
        "    print('DNS_OK')\n",
        encoding="utf-8",
    )
    pending = storage.prepare_python_run("check_sandbox.py")
    res = storage.execute_prepared_python(pending)
    assert res["returncode"] == 0
    assert "DEV_OK" in res["stdout"]
    assert "DNS_OK" in res["stdout"]
