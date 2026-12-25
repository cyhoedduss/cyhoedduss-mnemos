"""Unit tests for isolated model_probe cache, passive promotion, and demotion."""

from cyhoedduss.providers.model_probe import (
    CHAT_ONLY_TTL_SECONDS,
    FAILED_TTL_SECONDS,
    PROMOTED_TTL_SECONDS,
    get_probe_entry,
    get_promoted_models,
    record_probe_result,
    record_usage_outcome,
)


def test_probe_result_promoted_chat_only_and_rate_limited_preserves_status(tmp_path):
    cache = tmp_path / "model_probe_cache.json"
    now = 1_000_000.0

    entry = record_probe_result(
        "openrouter",
        "google/gemma-4-31b-it:free",
        chat_ok=True,
        tool_ok=True,
        latency_ms=650,
        reason="confirmed",
        cache_path=cache,
        now=now,
    )
    assert entry["status"] == "promoted"

    # Rate limit (429) must NOT demote or overwrite promoted status.
    kept = record_probe_result(
        "openrouter",
        "google/gemma-4-31b-it:free",
        chat_ok=False,
        tool_ok=False,
        rate_limited=True,
        reason="rate_limited",
        cache_path=cache,
        now=now + 10,
    )
    assert kept["status"] == "promoted"

    chat_only = record_probe_result(
        "openrouter",
        "vendor/no-tools:free",
        chat_ok=True,
        tool_ok=False,
        latency_ms=500,
        reason="tool_unsupported",
        cache_path=cache,
        now=now,
    )
    assert chat_only["status"] == "chat_only"

    preferred, promoted = get_promoted_models("openrouter", cache_path=cache, now=now + 30)
    assert preferred == ()
    assert promoted == ("google/gemma-4-31b-it:free",)


def test_passive_usage_promotes_to_promoted_then_preferred_and_demotes_on_3_failures(tmp_path):
    cache = tmp_path / "model_probe_cache.json"
    now = 2_000_000.0
    model = "scaledown/toolcall-fast:free"

    # Chat only first -> chat_only (not promoted)
    e1 = record_usage_outcome("openrouter", model, chat_ok=True, tool_ok=False, cache_path=cache, now=now)
    assert e1["status"] == "chat_only"

    # First real tool call succeeds -> auto-promoted!
    e2 = record_usage_outcome("openrouter", model, chat_ok=True, tool_ok=True, cache_path=cache, now=now + 1)
    assert e2["status"] == "promoted"

    # 8 more clean successes (total 10, tool_ok_count=2) -> preferred [utama]!
    for i in range(7):
        record_usage_outcome("openrouter", model, chat_ok=True, tool_ok=False, cache_path=cache, now=now + 2 + i)
    e_pref = record_usage_outcome("openrouter", model, chat_ok=True, tool_ok=True, cache_path=cache, now=now + 10)
    assert e_pref["status"] == "preferred"

    preferred, promoted = get_promoted_models("openrouter", cache_path=cache, now=now + 20)
    assert preferred == (model,)
    assert promoted == ()

    # HTTP 429 must NOT count as failure or demote.
    e_429 = record_usage_outcome("openrouter", model, chat_ok=False, rate_limited=True, cache_path=cache, now=now + 30)
    assert e_429["status"] == "preferred"

    def fail(reason, at):
        return record_usage_outcome(
            "openrouter", model, chat_ok=False, reason=reason, cache_path=cache, now=at
        )

    # Temporary errors never count, however often they happen.
    for i in range(9):
        assert fail("http_500", now + 31 + i)["status"] == "preferred"
    # 3 consecutive real failures demote immediately (even on the same day).
    assert fail("http_404", now + 50)["status"] != "failed"
    assert fail("http_404", now + 51)["status"] != "failed"
    e_demoted = fail("http_404", now + 52)
    assert e_demoted["status"] == "failed"

    preferred2, promoted2 = get_promoted_models("openrouter", cache_path=cache, now=now + 86_500)
    assert preferred2 == ()
    assert promoted2 == ()


def test_ttl_expiration_and_corrupt_cache_fail_closed(tmp_path):
    cache = tmp_path / "model_probe_cache.json"
    now = 3_000_000.0

    record_probe_result("gemini", "gemini-3.0-exp", chat_ok=True, tool_ok=True, cache_path=cache, now=now)
    record_probe_result("gemini", "gemini-chat-only", chat_ok=True, tool_ok=False, cache_path=cache, now=now)
    record_probe_result("gemini", "gemini-dead", chat_ok=False, tool_ok=False, cache_path=cache, now=now)

    assert get_probe_entry("gemini", "gemini-3.0-exp", cache_path=cache, now=now + PROMOTED_TTL_SECONDS - 1) is not None
    assert get_probe_entry("gemini", "gemini-3.0-exp", cache_path=cache, now=now + PROMOTED_TTL_SECONDS + 1) is not None
    assert get_probe_entry("gemini", "gemini-chat-only", cache_path=cache, now=now + CHAT_ONLY_TTL_SECONDS + 1) is None
    assert get_probe_entry("gemini", "gemini-dead", cache_path=cache, now=now + FAILED_TTL_SECONDS + 1) is None

    # Corrupt JSON fails closed cleanly
    cache.write_text("{not-valid-json", encoding="utf-8")
    assert get_promoted_models("gemini", cache_path=cache, now=now) == ((), ())
    assert get_probe_entry("gemini", "gemini-3.0-exp", cache_path=cache, now=now) is None
