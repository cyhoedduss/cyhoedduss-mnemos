"""Tests for automatic reasoning effort routing on zai, cloudflare, and openrouter."""

from cyhoedduss.models import ProviderRequest
from cyhoedduss.providers.cloudflare import CloudflareCompatibility
from cyhoedduss.providers.compatibility import detect_reasoning_effort
from cyhoedduss.providers.openrouter import OpenRouterCompatibility
from cyhoedduss.providers.zai import ZaiCompatibility


def _req(message: str, model: str, tools=()):
    return ProviderRequest(message=message, model=model, tools=tools)


def test_detect_reasoning_effort_levels():
    assert detect_reasoning_effort(_req("Halo", "m")) == "none"
    assert detect_reasoning_effort(_req("Jelaskan perbedaan REST dan GraphQL", "m")) == "low"
    assert detect_reasoning_effort(_req("Tolong debug kode ini:\n```py\nprint(1)\n```", "m")) == "medium"
    assert detect_reasoning_effort(_req("Lakukan analisis mendalam arsitektur sistem ini", "m")) == "high"
    assert detect_reasoning_effort(_req("a" * 1205, "m")) == "high"


def test_zai_auto_thinking_and_max_tokens():
    compat = ZaiCompatibility()

    casual = compat.encode_request(_req("OK", "glm-4.5-flash"))
    assert casual["thinking"] == {"type": "disabled"}
    assert casual["max_tokens"] == 4096

    tool_routine = compat.encode_request(
        _req(
            "Panggil tool get_current_time untuk Asia/Jakarta.",
            "glm-4.5-flash",
            tools=({"name": "get_current_time", "description": "Jam", "parameters": {"type": "object", "properties": {}}},),
        )
    )
    assert tool_routine["thinking"] == {"type": "disabled"}
    assert tool_routine["tool_choice"] == "auto"

    complex_task = compat.encode_request(_req("Tolong refactor dan optimasi fungsi ini", "glm-4.5-flash"))
    assert complex_task["thinking"] == {"type": "enabled"}


def test_cloudflare_auto_reasoning_and_max_completion_tokens():
    compat = CloudflareCompatibility()

    casual = compat.encode_request(_req("Halo!", "@cf/google/gemma-4-26b-a4b-it"))
    assert casual["reasoning_effort"] == "none"
    assert casual["max_completion_tokens"] == 2048
    assert "max_tokens" not in casual

    info = compat.encode_request(_req("Kenapa langit biru?", "@cf/google/gemma-4-26b-a4b-it"))
    assert info["reasoning_effort"] == "low"

    debug = compat.encode_request(_req("Fix bug TypeError pada loop ini", "@cf/google/gemma-4-26b-a4b-it"))
    assert debug["reasoning_effort"] == "medium"

    deep = compat.encode_request(_req("Buat desain sistem dan analisis mendalam", "@cf/google/gemma-4-26b-a4b-it"))
    assert deep["reasoning_effort"] == "max"


def test_openrouter_auto_reasoning_safe_minimal_floor():
    compat = OpenRouterCompatibility()

    casual = compat.encode_request(_req("OK", "openrouter/free"))
    assert casual["reasoning"] == {"effort": "minimal"}

    info = compat.encode_request(_req("Bagaimana cara kerja HTTPS?", "openrouter/free"))
    assert info["reasoning"] == {"effort": "low"}

    debug = compat.encode_request(_req("Bandingkan performa dua fungsi ini", "openrouter/free"))
    assert debug["reasoning"] == {"effort": "medium"}

    deep = compat.encode_request(_req("Audit lengkap arsitektur plugin", "openrouter/free"))
    assert deep["reasoning"] == {"effort": "high"}
